"""Proof-carrying robustness and repair certificates (RULEPROOF INFINITY research extension).

Research extension; not part of the submitted system.

The decision engine (:mod:`ruleproof.universal`, :mod:`ruleproof.obf_repair`) is large and
heuristic. This module re-derives the objects a verdict rests on and writes them as a
certificate that ``pcc/pcc-check`` verifies. That checker is extracted from the Coq development
``formal/theories/Pcc.v``, whose theorems say what an accepted certificate proves:

* ``robust``   -- every output of the stage chain applied to L(A) is in L(A)  (robust_ok)
* ``repair``   -- L(A) <= L(H) and every output is in L(H)                    (repair_ok, P1+P3)
* ``least``    -- moreover L(H) = L(A) | outputs: the least repair             (least_ok, P5)
* ``evadable`` -- c in L(A), x an output of c, x not in L(A)                   (evadable_ok)

Nothing produced here is trusted: a wrong image, invariant or witness is rejected by the
checker. What *is* trusted is the binding of the certificate to the rule and the generator: that
the class-level automata written here denote the rule's language and ArgFuscator's stages
(docs/infinity/FORMAL_CONTRACT.md, "trusted computing base").

Class abstraction. All automata are written over a partition of the code points into classes
such that every label is a union of classes. Case-flip outputs need the partition to be closed
under the flip: a class whose characters flip to single characters is mapped into a single class,
and every character written by a multi-character flip (U+00DF -> "SS" writes 'S') is a singleton
class, so that the class-level image of a multi-character flip is exact. Strings written by a transducer use singleton
classes. Under these conditions the class-level image is the character-level image of the
class-saturated languages involved, in both directions (Proposition A in FORMAL_CONTRACT.md),
and the partition is additionally refined so that the flip maps each class *onto* its target
class (needed for the exactness direction, P5).
"""
from __future__ import annotations

import bisect
import hashlib
from collections import deque
from typing import Optional

from .charset import CharSet, MAXCP
from . import sfa

FLIP = "flip"


# ============================================================================= class partition
class Partition:
    """A partition of [0, MAXCP] into classes; every given CharSet is a union of classes."""

    def __init__(self, charsets, singles: str = "", flip: bool = False):
        sets = [cs for cs in charsets if not cs.is_empty()]
        singles = set(singles)
        if flip:
            # every character written by a multi-character flip (e.g. 'S' of the flip of 'ß')
            # must be a singleton class: the chain writes that fixed character, and a wider
            # class would over-approximate the image (Proposition A needs fixed character words)
            singles |= _multi_flip_chars()
        sets += [CharSet.of(ch) for ch in singles]
        pts = {0, MAXCP + 1}
        for cs in sets:
            for lo, hi in cs.iv:
                pts.add(lo)
                pts.add(hi + 1)
        pts = sorted(pts)
        sig = [0] * (len(pts) - 1)
        for i, cs in enumerate(sets):
            bit = 1 << i
            for lo, hi in cs.iv:
                for j in range(bisect.bisect_left(pts, lo), bisect.bisect_left(pts, hi + 1)):
                    sig[j] |= bit
        groups = {}
        for j, s in enumerate(sig):
            groups.setdefault(s, []).append((pts[j], pts[j + 1] - 1))
        classes = [CharSet(ivs) for ivs in groups.values()]
        if flip:
            classes = _flip_refine(classes)
        self._set(classes)

    def _set(self, classes):
        # a cached flip word refers to the old classes (internal review R3-2)
        self.__dict__.pop("_fw_cache", None)
        classes.sort(key=lambda c: c.iv[0][0])
        self.classes = classes
        self.n = len(classes)
        starts = []
        for k, c in enumerate(classes):
            for lo, hi in c.iv:
                starts.append((lo, hi, k))
        starts.sort()
        self._lo = [s[0] for s in starts]
        self._iv = starts
        self._mask_cache = {}

    def cls(self, ch) -> int:
        cp = ch if isinstance(ch, int) else ord(ch)
        i = bisect.bisect_right(self._lo, cp) - 1
        lo, hi, k = self._iv[i]
        if not lo <= cp <= hi:
            raise ValueError("code point outside the class table")
        return k

    def mask(self, cs: CharSet) -> int:
        """Bitmask of the classes making up cs (asserts that cs is a union of classes)."""
        key = cs.iv
        hit = self._mask_cache.get(key)
        if hit is not None:
            return hit
        m = 0
        covered = 0
        for lo, hi in cs.iv:
            i = bisect.bisect_right(self._lo, lo) - 1
            while i < len(self._iv) and self._iv[i][0] <= hi:
                l2, h2, k = self._iv[i]
                if h2 >= lo:
                    m |= 1 << k
                i += 1
        for k in iter_bits(m):
            covered += _size(self.classes[k])
        if covered != _size(cs):
            raise ValueError("a label is not a union of classes")
        self._mask_cache[key] = m
        return m

    def word(self, s: str) -> list:
        return [self.cls(ch) for ch in s]


def _size(cs: CharSet) -> int:
    return sum(hi - lo + 1 for lo, hi in cs.iv)


def iter_bits(m: int):
    k = 0
    while m:
        if m & 1:
            yield k
        m >>= 1
        k += 1


def bits(m: int) -> list:
    out, k = [], 0
    while m:
        low = (m & -m).bit_length() - 1
        out.append(low)
        m &= m - 1
    return out


def ivs_of_mask(m: int) -> list:
    """[(lo, hi)] class-id intervals of a bitmask."""
    out = []
    for k in bits(m):
        if out and out[-1][1] == k - 1:
            out[-1] = (out[-1][0], k)
        else:
            out.append((k, k))
    return out


def _multi_flip_chars() -> set:
    return {ch for v in sfa.js_tables()["flip"].values() if len(v) > 1 for ch in v}


def _flip_targets(cs: CharSet):
    """{char: flip string} for the characters of cs that the JS case flip changes."""
    t = sfa.js_tables()["flip"]
    keys = sfa._FLIP_KEYS or sorted(t)
    sfa._FLIP_KEYS = keys
    out = {}
    for lo, hi in cs.iv:
        for k in keys[bisect.bisect_left(keys, lo):bisect.bisect_right(keys, hi)]:
            out[k] = t[k]
    return out


def _flip_refine(classes):
    """Refine until (1) every class has one flip class word and (2) a single-character flip maps
    its class onto the target class."""
    while True:
        part = _Lookup(classes)
        changed = False
        new = []
        for k, c in enumerate(classes):
            moved = _flip_targets(c)
            groups = {}
            for cp, v in moved.items():
                groups.setdefault(tuple(part.cls(ord(ch)) for ch in v), []).append(cp)
            fixed = sfa.cs_minus(c, CharSet([(cp, cp) for cp in moved]))
            if not fixed.is_empty():
                groups.setdefault((k,), [])
            # multi-character flips: singleton classes (their word is fixed)
            pieces = []
            for key, cps in groups.items():
                if len(key) > 1:
                    pieces.extend(CharSet([(cp, cp)]) for cp in cps)
                elif key == (k,):
                    pieces.append(sfa.cs_or(fixed, CharSet([(cp, cp) for cp in cps])))
                else:
                    pieces.append(CharSet([(cp, cp) for cp in cps]))
            pieces = [p for p in pieces if not p.is_empty()]
            if len(pieces) > 1:
                changed = True
            new.extend(pieces)
        classes = new
        if changed:
            continue
        # onto: the image of each single-character-flip class must be its whole target class
        part = _Lookup(classes)
        split = False
        new = list(classes)
        for k, c in enumerate(classes):
            moved = _flip_targets(c)
            fixed = sfa.cs_minus(c, CharSet([(cp, cp) for cp in moved]))
            img = sfa.cs_or(fixed, CharSet([(ord(v), ord(v)) for v in moved.values() if len(v) == 1]))
            if any(len(v) > 1 for v in moved.values()):
                continue
            if img.is_empty():
                continue
            j = part.cls(img.iv[0][0])
            tgt = new[j]
            inside = sfa.cs_and(tgt, img)
            rest = sfa.cs_minus(tgt, img)
            if not rest.is_empty() and not inside.is_empty():
                new[j] = inside
                new.append(rest)
                split = True
                break
        classes = new
        if not split:
            return classes


class _Lookup:
    def __init__(self, classes):
        iv = sorted((lo, hi, k) for k, c in enumerate(classes) for lo, hi in c.iv)
        self._lo = [x[0] for x in iv]
        self._iv = iv

    def cls(self, cp: int) -> int:
        i = bisect.bisect_right(self._lo, cp) - 1
        return self._iv[i][2]


# ============================================================================= class-level automata
class CNFA:
    """init, fin: sets; edges[q] = [(mask or None, q')]."""
    __slots__ = ("init", "fin", "edges")

    def __init__(self, n=0):
        self.init, self.fin = set(), set()
        self.edges = [[] for _ in range(n)]

    def new(self) -> int:
        self.edges.append([])
        return len(self.edges) - 1

    def __len__(self):
        return len(self.edges)


class CSFT:
    """edges[t] = [(gmask or None, out, t')], out in ('N',), ('C',), ('S', mask)."""
    __slots__ = ("init", "fin", "edges")

    def __init__(self, n=0):
        self.init, self.fin = set(), set()
        self.edges = [[] for _ in range(n)]

    def new(self) -> int:
        self.edges.append([])
        return len(self.edges) - 1

    def __len__(self):
        return len(self.edges)

    def flat(self):
        """The edge list in the order written to the certificate (indices of runs)."""
        return [(t, g, o, t2) for t in range(len(self.edges)) for g, o, t2 in self.edges[t]]


def cnfa_of(m: sfa.SNFA, P: Partition) -> CNFA:
    out = CNFA(len(m))
    for s in range(len(m)):
        for cs, t in m.trans[s]:
            out.edges[s].append((P.mask(cs), t))
        for t in m.eps[s]:
            out.edges[s].append((None, t))
    out.init, out.fin = set(m.start), set(m.final)
    return out


def csft_of(T: sfa.SFT, P: Partition) -> CSFT:
    """Normalised class-level transducer: each edge reads at most one class and writes at most
    one class; strings and multi-character flips become chains of fresh states."""
    out = CSFT(len(T))
    out.init, out.fin = set(T.start), set(T.final)

    def chain(s, g, classes_seq, t, first_out=None):
        """s --g/first--> m1 --/c1--> ... --> t, writing the classes in sequence."""
        if not classes_seq:
            out.edges[s].append((g, ("N",), t))
            return
        cur = s
        for i, cm in enumerate(classes_seq):
            nxt = t if i == len(classes_seq) - 1 else out.new()
            out.edges[cur].append((g if i == 0 else None, ("S", cm), nxt))
            cur = nxt

    for s in range(len(T)):
        for guard, o, t in T.trans[s]:
            g = None if guard is None else P.mask(guard)
            kind = o[0]
            if kind == "copy":
                out.edges[s].append((g, ("C",), t))
            elif kind == "set":
                out.edges[s].append((g, ("S", P.mask(o[1])), t))
            elif kind == "str":
                chain(s, g, [1 << P.cls(ch) for ch in o[1]], t)
            elif kind == "flip":
                groups = {}
                for k in bits(g):
                    groups.setdefault(_flip_word(P, k), 0)
                    groups[_flip_word(P, k)] |= 1 << k
                for word, gm in groups.items():
                    if word == ("self",):
                        out.edges[s].append((gm, ("C",), t))
                    else:
                        chain(s, gm, [1 << c for c in word], t)
            else:
                raise ValueError(kind)
    return out




def _flip_word(P: Partition, k: int):
    """The class word written by the case flip of any character of class k ("self": the flip
    maps the class onto itself, so writing a copy is exact)."""
    # cached on the partition itself (an id()-keyed global cache returned stale words once a
    # partition was freed and its id reused: found by test_class_abstraction_differential)
    cache = P.__dict__.setdefault("_fw_cache", {})
    key = k
    hit = cache.get(key)
    if hit is None:
        c = P.classes[k]
        moved = _flip_targets(c)
        words = {tuple(P.cls(ord(ch)) for ch in v) for v in moved.values()}
        if _size(c) > len(moved):
            words.add((k,))
        if len(words) != 1:
            raise ValueError("flip is not class-uniform")
        w = words.pop()
        if w == (k,) and all(len(v) == 1 for v in moved.values()):
            # copy is exact only if the flip is a bijection of the class onto itself
            img = {ord(v) for v in moved.values()}
            if img == set(moved):
                w = ("self",)
        hit = cache[key] = w
    return hit


def csft_restrict(K: sfa.SNFA, P: Partition) -> CSFT:
    """The identity relation on L(K): a transducer copying along K."""
    out = CSFT(len(K))
    for s in range(len(K)):
        for cs, t in K.trans[s]:
            out.edges[s].append((P.mask(cs), ("C",), t))
        for t in K.eps[s]:
            out.edges[s].append((None, ("N",), t))
    out.init, out.fin = set(K.start), set(K.final)
    return out


# ============================================================================= images
def moves(A: CNFA, T: CSFT, a: int, t: int):
    """[(emission mask or None, (a', t'))] as in Pcc.moves."""
    out = []
    for lab, a2 in A.edges[a]:
        if lab is None:
            out.append((None, (a2, t)))
    for g, o, t2 in T.edges[t]:
        if g is None:
            out.append((o[1] if o[0] == "S" else None, (a, t2)))
        else:
            for lab, a2 in A.edges[a]:
                if lab is None:
                    continue
                inter = g & lab
                if not inter:
                    continue
                if o[0] == "N":
                    out.append((None, (a2, t2)))
                elif o[0] == "S":
                    out.append((o[1], (a2, t2)))
                else:
                    out.append((inter, (a2, t2)))
    return out


class Budget(MemoryError):
    pass


def image(A: CNFA, T: CSFT, max_configs: Optional[int] = None):
    """(B, mu, dead): B accepts T(L(A)); mu maps each live configuration to its B state (a
    forward-bisimulation quotient of the live product); dead lists the configurations from
    which no final configuration is reachable."""
    ids, confs, succ = {}, [], []
    q = deque()

    def cid(c):
        i = ids.get(c)
        if i is None:
            i = ids[c] = len(confs)
            confs.append(c)
            succ.append(None)
            q.append(i)
            if max_configs is not None and len(confs) > max_configs:
                raise Budget(f"more than {max_configs} product configurations")
        return i

    for a in A.init:
        for t in T.init:
            cid((a, t))
    while q:
        i = q.popleft()
        a, t = confs[i]
        succ[i] = [(e, cid(c2)) for e, c2 in moves(A, T, a, t)]
    n = len(confs)
    final = [confs[i][0] in A.fin and confs[i][1] in T.fin for i in range(n)]
    # live = co-reachable to a final configuration
    rev = [[] for _ in range(n)]
    for i in range(n):
        for _, j in succ[i]:
            rev[j].append(i)
    live = [False] * n
    st = [i for i in range(n) if final[i]]
    for i in st:
        live[i] = True
    while st:
        j = st.pop()
        for i in rev[j]:
            if not live[i]:
                live[i] = True
                st.append(i)
    # forward bisimulation on the live part
    L = [i for i in range(n) if live[i]]
    blk = {i: (1 if final[i] else 0) for i in L}
    k = len(set(blk.values()))
    while True:
        sig = {}
        new = {}
        for i in L:
            per = {}
            eps = set()
            for e, j in succ[i]:
                if not live[j]:
                    continue
                b = blk[j]
                if e is None:
                    eps.add(b)
                else:
                    per[b] = per.get(b, 0) | e
            key = (final[i], frozenset(per.items()), frozenset(eps))
            new[i] = sig.setdefault(key, len(sig))
        if len(sig) == k:
            blk = new
            break
        blk, k = new, len(sig)
    B = CNFA(k)
    done = set()
    for i in L:
        r = blk[i]
        if final[i]:
            B.fin.add(r)
        if r in done:
            continue
        done.add(r)
        per, eps = {}, set()
        for e, j in succ[i]:
            if not live[j]:
                continue
            if e is None:
                eps.add(blk[j])
            else:
                per[blk[j]] = per.get(blk[j], 0) | e
        for r2, m in per.items():
            B.edges[r].append((m, r2))
        for r2 in eps:
            B.edges[r].append((None, r2))
    for a in A.init:
        for t in T.init:
            i = ids[(a, t)]
            if live[i]:
                B.init.add(blk[i])
    mu = [(confs[i][0], confs[i][1], blk[i]) for i in L]
    dead = [confs[i] for i in range(n) if not live[i]]
    return B, mu, dead


def union(A: CNFA, B: CNFA) -> CNFA:
    """The same encoding as Pcc.union_nfa (2q for A, 2q+1 for B)."""
    n = 2 * max(len(A), len(B)) + 2
    out = CNFA(n)
    for q in range(len(A)):
        for lab, q2 in A.edges[q]:
            out.edges[2 * q].append((lab, 2 * q2))
    for q in range(len(B)):
        for lab, q2 in B.edges[q]:
            out.edges[2 * q + 1].append((lab, 2 * q2 + 1))
    out.init = {2 * q for q in A.init} | {2 * q + 1 for q in B.init}
    out.fin = {2 * q for q in A.fin} | {2 * q + 1 for q in B.fin}
    return out


# ============================================================================= inclusion
def _eclose(T: CNFA, S) -> frozenset:
    seen = set(S)
    st = list(S)
    while st:
        u = st.pop()
        for lab, v in T.edges[u]:
            if lab is None and v not in seen:
                seen.add(v)
                st.append(v)
    return frozenset(seen)


def _post(T: CNFA, S, x: int) -> frozenset:
    out = set()
    bit = 1 << x
    for s in S:
        for lab, v in T.edges[s]:
            if lab is not None and lab & bit:
                out.add(v)
    return _eclose(T, out)


def inclusion(S: CNFA, T: CNFA, max_entries: Optional[int] = None):
    """(inv, None) with inv an inclusion invariant for L(S) <= L(T), or (None, word) with a
    word of L(S) - L(T) (as class ids)."""
    anti = {}                        # q -> list of minimal frozensets
    parent = {}
    q0 = _eclose(T, T.init)
    work = deque()

    def add(q, P, par):
        lst = anti.setdefault(q, [])
        for P2 in lst:
            if P2 <= P:
                return
        lst[:] = [P2 for P2 in lst if not P <= P2]
        lst.append(P)
        parent[(q, P)] = par
        work.append((q, P))
        if max_entries is not None and len(parent) > max_entries:
            raise Budget(f"more than {max_entries} invariant entries")

    for q in S.init:
        add(q, q0, None)
    memo = {}
    while work:
        q, P = work.popleft()
        if P not in anti.get(q, ()):
            continue                 # superseded by a smaller set
        if q in S.fin and not (P & T.fin):
            w = []
            node = (q, P)
            while parent[node] is not None:
                node, x = parent[node]
                if x is not None:
                    w.append(x)
            return None, w[::-1]
        for lab, q2 in S.edges[q]:
            if lab is None:
                add(q2, P, ((q, P), None))
            else:
                for x in bits(lab):
                    key = (P, x)
                    P2 = memo.get(key)
                    if P2 is None:
                        P2 = memo[key] = _post(T, P, x)
                    add(q2, P2, ((q, P), x))
    inv = [(q, sorted(P)) for q, lst in anti.items() for P in lst]
    return inv, None


def embedding_inv(n_states: int, f, T: "CNFA"):
    """Inclusion invariant for L(S) <= L(T) when T contains a copy of S's edges under the state
    map f (q -> f(q)), e.g. T = union(S, B) with f(q) = 2q. Each entry is the epsilon-closure in
    T of {f(q)}: the checker needs epsilon-closed target sets (an entry (q, [f(q)]) is rejected
    as soon as S has an epsilon edge)."""
    return [(q, sorted(_eclose(T, {f(q)}))) for q in range(n_states)]


def least_certificate(P, A, sfts, meta=None, max_configs=None, chain=None):
    """(text, H, chain): the least repair H = A | chain(A) with its 'least' certificate, using
    embedding invariants (no inclusion search)."""
    ch = chain or Chain(P, A, sfts, max_configs)
    H = union(A, ch.last)
    cert = Certificate(P, meta)
    st = ch.write(cert)
    cert.nfa("H", H)
    cert.inv("INV1", embedding_inv(len(A), lambda q: 2 * q, H))
    cert.inv("INV3", embedding_inv(len(ch.last), lambda q: 2 * q + 1, H))
    cert.inv("INV5", embedding_inv(len(H), lambda q: q, H))
    cert.claim("least", "A", "H", st, "INV1", "INV3", "INV5")
    return cert.text(), H, ch


# ============================================================================= witnesses
def find_run(T: CSFT, w: list, u: list):
    """A run of T reading w and writing u: (t0, [(edge index, k, e)]) or None."""
    flat = T.flat()
    by_src = {}
    for idx, (t, g, o, t2) in enumerate(flat):
        by_src.setdefault(t, []).append((idx, g, o, t2))
    start = [(t, 0, 0) for t in T.init]
    par = {s: None for s in start}
    q = deque(start)
    while q:
        t, i, j = q.popleft()
        if i == len(w) and j == len(u) and t in T.fin:
            steps = []
            node = (t, i, j)
            while par[node] is not None:
                node, step = par[node]
                steps.append(step)
            return node[0], steps[::-1]
        for idx, g, o, t2 in by_src.get(t, ()):
            if g is None:
                k, i2 = None, i
            else:
                if i >= len(w) or not (g >> w[i]) & 1:
                    continue
                k, i2 = w[i], i + 1
            if o[0] == "N" or (o[0] == "C" and k is None):
                e, j2 = None, j
            else:
                if j >= len(u):
                    continue
                y = u[j]
                if o[0] == "S" and not (o[1] >> y) & 1:
                    continue
                if o[0] == "C" and y != k:
                    continue
                e, j2 = y, j + 1
            nxt = (t2, i2, j2)
            if nxt not in par:
                par[nxt] = ((t, i, j), (idx, k, e))
                q.append(nxt)
    return None


def reject_sets(A: CNFA, x: list):
    """The exact reachable state sets along x (a rejection certificate when x is rejected)."""
    S = _eclose(A, A.init)
    out = [sorted(S)]
    for k in x:
        S = _post(A, S, k)
        out.append(sorted(S))
    return out


# ============================================================================= writer
def _iv_str(m: int) -> str:
    return ",".join(f"{lo}-{hi}" for lo, hi in ivs_of_mask(m))


class Certificate:
    def __init__(self, P: Partition, meta: Optional[dict] = None):
        self.P = P
        self.lines = ["PCC 1"]
        for k, v in (meta or {}).items():
            self.lines.append(f"meta {k} {v}")
        self.lines.append(f"classes {P.n}")
        for k, c in enumerate(P.classes):
            for lo, hi in c.iv:
                self.lines.append(f"class {k} {lo} {hi}")
        self.claimed = False

    def nfa(self, name: str, A: CNFA):
        L = self.lines
        L.append(f"nfa {name}")
        L.append("i " + " ".join(map(str, sorted(A.init))))
        L.append("f " + " ".join(map(str, sorted(A.fin))))
        for q in range(len(A)):
            for lab, q2 in A.edges[q]:
                L.append(f"e {q} {'-' if lab is None else _iv_str(lab)} {q2}")
        L.append("end")

    def sft(self, name: str, T: CSFT):
        L = self.lines
        L.append(f"sft {name}")
        L.append("i " + " ".join(map(str, sorted(T.init))))
        L.append("f " + " ".join(map(str, sorted(T.fin))))
        for t, g, o, t2 in T.flat():
            out = {"N": "N", "C": "C"}.get(o[0]) or "S:" + _iv_str(o[1])
            L.append(f"t {t} {'-' if g is None else _iv_str(g)} {out} {t2}")
        L.append("end")

    def stage(self, name: str, tname: str, bname: str, mu, dead):
        L = self.lines
        L.append(f"stage {name} {tname} {bname}")
        L.extend(f"m {a} {t} {r}" for a, t, r in mu)
        L.extend(f"d {a} {t}" for a, t in dead)
        L.append("end")

    def inv(self, name: str, inv):
        L = self.lines
        L.append(f"inv {name}")
        L.extend(f"{q} " + " ".join(map(str, S)) if S else f"{q}" for q, S in inv)
        L.append("end")

    def word(self, name: str, w):
        self.lines.append(f"word {name} " + " ".join(map(str, w)))

    def rej(self, name: str, sets):
        L = self.lines
        L.append(f"rej {name}")
        L.extend(" ".join(map(str, S)) if S else "-" for S in sets)
        L.append("end")

    def wstage(self, name, tname, uname, t0, steps):
        L = self.lines
        L.append(f"wstage {name} {tname} {uname} {t0}")
        f = lambda v: "-" if v is None else str(v)
        L.extend(f"{i} {f(k)} {f(e)}" for i, k, e in steps)
        L.append("end")

    def claim(self, *parts):
        if self.claimed:
            raise ValueError("certificate already has a claim")
        self.claimed = True
        self.lines.append("claim " + " ".join(parts))

    def text(self) -> str:
        return "\n".join(self.lines) + "\n"

    def sha256(self) -> str:
        return hashlib.sha256(self.text().encode()).hexdigest()


# ============================================================================= certified claims
class Chain:
    """A source automaton A (class level) and the chain of its stage images."""

    def __init__(self, P: Partition, A: CNFA, sfts, max_configs: Optional[int] = None):
        self.P, self.A, self.sfts = P, A, sfts
        self.langs, self.mus, self.deads = [A], [], []
        for T in sfts:
            B, mu, dead = image(self.langs[-1], T, max_configs=max_configs)
            self.langs.append(B)
            self.mus.append(mu)
            self.deads.append(dead)

    @property
    def last(self) -> CNFA:
        return self.langs[-1]

    def write(self, cert: Certificate, prefix="s") -> str:
        cert.nfa("A", self.A)
        names = []
        for i, T in enumerate(self.sfts):
            cert.sft(f"T{i}", T)
            cert.nfa(f"B{i}", self.langs[i + 1])
            cert.stage(f"{prefix}{i}", f"T{i}", f"B{i}", self.mus[i], self.deads[i])
            names.append(f"{prefix}{i}")
        return ",".join(names) or "-"


def robust_certificate(P, A, sfts, meta=None, max_configs=None, max_entries=None, ccs=None):
    """(certificate text or None, counterexample class word or None). With ``ccs`` (the
    character-level stages, ccsft_of / ccsft_restrict of the same stages), a PCC 2 certificate
    whose class stages the checker derives from them."""
    ch = Chain(P, A, sfts, max_configs)
    inv, cex = inclusion(ch.last, A, max_entries)
    if inv is None:
        return None, cex
    cert = Certificate(P, meta) if ccs is None else Certificate2(P, meta)
    st = ch.write(cert) if ccs is None else write_chars(ch, cert, ccs)
    cert.inv("INV", inv)
    cert.claim("robust" if ccs is None else "robust_c", "A", st, "INV")
    return cert.text(), None


def repair_certificate(P, A, H, sfts, least=False, meta=None, max_configs=None, max_entries=None,
                       ccs=None):
    """Certificate that H is a repair of A (P1, P3) and, with ``least``, the least one (P5).
    Returns (text, None) or (None, reason)."""
    ch = Chain(P, A, sfts, max_configs)
    inv1, c1 = inclusion(A, H, max_entries)
    if inv1 is None:
        return None, ("P1", c1)
    inv3, c3 = inclusion(ch.last, H, max_entries)
    if inv3 is None:
        return None, ("P3", c3)
    cert = Certificate(P, meta) if ccs is None else Certificate2(P, meta)
    st = ch.write(cert) if ccs is None else write_chars(ch, cert, ccs)
    sfx = "" if ccs is None else "_c"
    cert.nfa("H", H)
    cert.inv("INV1", inv1)
    cert.inv("INV3", inv3)
    if least:
        inv5, c5 = inclusion(H, union(A, ch.last), max_entries)
        if inv5 is None:
            return None, ("P5", c5)
        cert.inv("INV5", inv5)
        cert.claim("least" + sfx, "A", "H", st, "INV1", "INV3", "INV5")
    else:
        cert.claim("repair" + sfx, "A", "H", st, "INV1", "INV3")
    return cert.text(), None


def least_repair(P, A, sfts, max_configs=None):
    """The least repair L(A) | outputs, as a class-level automaton, with its chain."""
    ch = Chain(P, A, sfts, max_configs)
    return union(A, ch.last), ch


def evadable_certificate(P, A, sfts, c, xs, meta=None):
    """xs: the intermediate words written by each stage (last = the evading output)."""
    cert = Certificate(P, meta)
    cert.nfa("A", A)
    w = c if isinstance(c, list) else P.word(c)
    cert.word("C", w)
    names = []
    prev = w
    for i, (T, x) in enumerate(zip(sfts, xs)):
        cert.sft(f"T{i}", T)
        u = P.word(x) if isinstance(x, str) else x
        cert.word(f"W{i}", u)
        r = find_run(T, prev, u)
        if r is None:
            return None, f"stage {i}: no run"
        t0, steps = r
        cert.wstage(f"w{i}", f"T{i}", f"W{i}", t0, steps)
        names.append(f"w{i}")
        prev = u
    cert.word("X", prev)
    cert.rej("REJ", reject_sets(A, prev))
    cert.claim("evadable", "A", "C", "X", ",".join(names) or "-", "REJ")
    return cert.text(), None


# ============================================================================= Proposition A check
class WFError(ValueError):
    """The partition or a stage transducer violates the conditions of Proposition A."""


def check_wf(P: Partition, stages) -> dict:
    """Independent re-check of the conditions of Proposition A (`wf` in formal/theories/
    ClassAbs.v) for the character-level stages of a chain, recomputed from the raw JS case-flip
    table and the partition. It shares no code with `_flip_refine` or `_flip_word`.

    stages: [(kind, obj)] with kind "restrict" (an SNFA) or "sft" (an sfa.SFT), as in
    certify.stage_sfts. Checks:
    - the classes are nonempty, pairwise disjoint and cover [0, MAXCP] (cls_lt, cls_onto);
    - every guard, automaton label and set output is exactly a union of classes;
    - every character written by a string output is a singleton class;
    - for a flip under guard g, for every class k of g: either every character of k flips to the
      same multi-character word, each of whose characters is a singleton class; or every
      character flips to one character, the image of k is exactly one class j, and when j = k
      the flip is a bijection of k (the producer then writes a copy), otherwise onto j (it writes
      the set {j}).
    Raises WFError on the first violation; returns counts otherwise."""
    flip = sfa.js_tables()["flip"]
    keys = sorted(flip)
    cls_list = P.classes
    # partition: nonempty, disjoint, covering
    ivs = sorted((lo, hi) for c in cls_list for lo, hi in c.iv)
    if any(c.is_empty() for c in cls_list):
        raise WFError("empty class")
    nxt = 0
    for lo, hi in ivs:
        if lo != nxt:
            raise WFError(f"classes overlap or leave a gap at U+{nxt:04X}")
        nxt = hi + 1
    if nxt != MAXCP + 1:
        raise WFError("classes do not cover the code space")

    def union_of_classes(cs: CharSet, what: str):
        # every class meeting cs must lie inside it: compare sizes of the covering classes
        meet = set()
        for lo, hi in cs.iv:
            i = bisect.bisect_right(P._lo, lo) - 1
            while i < len(P._iv) and P._iv[i][0] <= hi:
                if P._iv[i][1] >= lo:
                    meet.add(P._iv[i][2])
                i += 1
        total = sum(_size(cls_list[k]) for k in meet)
        if total != _size(cs):
            raise WFError(f"{what} is not a union of classes")
        return meet

    flip_cache = {}

    def flip_class(k: int):
        hit = flip_cache.get(k)
        if hit is not None:
            return hit
        c = cls_list[k]
        moved = {}
        for lo, hi in c.iv:
            for cp in keys[bisect.bisect_left(keys, lo):bisect.bisect_right(keys, hi)]:
                moved[cp] = flip[cp]
        n_fixed = _size(c) - len(moved)
        words = set(moved.values())
        if any(len(v) > 1 for v in words):
            if len(words) != 1 or n_fixed:
                raise WFError(f"class {k}: multi-character flip is not uniform")
            w = next(iter(words))
            for ch in w:
                if _size(cls_list[P.cls(ord(ch))]) != 1:
                    raise WFError(f"class {k}: multi-character flip writes a non-singleton class")
            hit = ("word", w)
        else:
            img_pts = {ord(v) for v in words}
            img_cls = {P.cls(cp) for cp in img_pts}
            if n_fixed:
                img_cls.add(k)
            if len(img_cls) != 1:
                raise WFError(f"class {k}: flip image meets {len(img_cls)} classes")
            j = img_cls.pop()
            # image of k (fixed characters map to themselves) must be all of class j
            fixed = sfa.cs_minus(c, CharSet([(cp, cp) for cp in moved]))
            img = sfa.cs_or(fixed, CharSet([(cp, cp) for cp in img_pts])) if img_pts else fixed
            if img.iv != cls_list[j].iv:
                raise WFError(f"class {k}: flip is not onto class {j}")
            # j = k: onto a finite set of the same size, hence a bijection (a copy is exact)
            hit = ("class", j)
        flip_cache[k] = hit
        return hit

    n = {"transitions": 0, "flip_classes": 0, "string_chars": 0}
    for kind, obj in stages:
        if kind == "restrict":
            for s in range(len(obj)):
                for cs, _ in obj.trans[s]:
                    union_of_classes(cs, "automaton label")
            continue
        for row in obj.trans:
            for guard, o, _ in row:
                n["transitions"] += 1
                meet = union_of_classes(guard, "guard") if guard is not None else set()
                if o[0] == "set":
                    union_of_classes(o[1], "set output")
                elif o[0] == "str":
                    for ch in o[1]:
                        n["string_chars"] += 1
                        if _size(cls_list[P.cls(ord(ch))]) != 1:
                            raise WFError("a string output writes a non-singleton class")
                elif o[0] == "flip":
                    for k in meet:
                        flip_class(k)
                        n["flip_classes"] += 1
    return n


# ============================================================================= closure refutation (E3)
def word_cnfa(w: list) -> CNFA:
    A = CNFA(len(w) + 1)
    for i, k in enumerate(w):
        A.edges[i].append((1 << k, i + 1))
    A.init, A.fin = {0}, {len(w)}
    return A


def accepts(A: CNFA, w: list) -> bool:
    S = _eclose(A, A.init)
    for k in w:
        S = _post(A, S, k)
        if not S:
            return False
    return bool(S & A.fin)


def invert_csft(T: CSFT) -> CSFT:
    """The inverse relation: reads what T writes and writes what T reads."""
    out = CSFT(len(T))
    out.init, out.fin = set(T.init), set(T.fin)
    for t in range(len(T)):
        for g, o, t2 in T.edges[t]:
            if o[0] == "C":
                out.edges[t].append((g, ("C",), t2))
            elif o[0] == "S":
                out.edges[t].append((o[1], ("N",) if g is None else ("S", g), t2))
            else:  # ("N",)
                out.edges[t].append((None, ("N",) if g is None else ("S", g), t2))
    return out


def intersect_cnfa(A: CNFA, B: CNFA, max_states: Optional[int] = None) -> CNFA:
    ids = {}
    out = CNFA(0)
    q = deque()

    def sid(p):
        i = ids.get(p)
        if i is None:
            i = ids[p] = out.new()
            q.append(p)
            if max_states is not None and len(ids) > max_states:
                raise Budget(f"more than {max_states} product states")
        return i

    for a in A.init:
        for b in B.init:
            out.init.add(sid((a, b)))
    while q:
        a, b = p = q.popleft()
        i = ids[p]
        if a in A.fin and b in B.fin:
            out.fin.add(i)
        for la, a2 in A.edges[a]:
            if la is None:
                out.edges[i].append((None, sid((a2, b))))
        for lb, b2 in B.edges[b]:
            if lb is None:
                out.edges[i].append((None, sid((a, b2))))
        for la, a2 in A.edges[a]:
            if la is None:
                continue
            for lb, b2 in B.edges[b]:
                if lb is not None and la & lb:
                    out.edges[i].append((la & lb, sid((a2, b2))))
    return out


def some_word(A: CNFA) -> Optional[list]:
    """A shortest word of L(A) (breadth-first on epsilon-closed state sets is not needed: a
    plain BFS over states with epsilon edges of cost 0 gives a shortest word), or None."""
    INF = None
    dist = {}
    par = {}
    dq = deque()
    for s in A.init:
        dist[s] = 0
        par[s] = None
        dq.append(s)
    while dq:
        u = dq.popleft()
        if u in A.fin:
            w = []
            while par[u] is not None:
                u, k = par[u]
                if k is not None:
                    w.append(k)
            return w[::-1]
        for lab, v in A.edges[u]:
            d = dist[u] + (0 if lab is None else 1)
            if v not in dist or d < dist[v]:
                dist[v] = d
                par[v] = (u, None if lab is None else (lab & -lab).bit_length() - 1)
                if lab is None:
                    dq.appendleft(v)
                else:
                    dq.append(v)
    return INF


def sample_words(A: CNFA, n: int, rnd, max_len: int = 80) -> list:
    """Up to n random words of L(A) (random walks steered to a final state)."""
    rev = [[] for _ in range(len(A))]
    for u in range(len(A)):
        for lab, v in A.edges[u]:
            rev[v].append((lab, u))
    dist = {f: 0 for f in A.fin}
    dq = deque(A.fin)
    while dq:                                    # 0-1 BFS backwards: letters to a final state
        v = dq.popleft()
        for lab, u in rev[v]:
            d = dist[v] + (0 if lab is None else 1)
            if u not in dist or d < dist[u]:
                dist[u] = d
                dq.appendleft(u) if lab is None else dq.append(u)
    starts = [s for s in A.init if s in dist]
    out = []
    if not starts:
        return out
    for _ in range(n):
        u = rnd.choice(starts)
        w = []
        target = rnd.randint(0, max_len // 2)
        for _step in range(10 * max_len):
            if u in A.fin and (len(w) >= target or not A.edges[u]) and rnd.random() < 0.7:
                break
            opts = [(lab, v) for lab, v in A.edges[u] if v in dist]
            if len(w) >= target:                 # steer home
                opts = [o for o in opts if dist[o[1]] < dist[u] or
                        (o[0] is None and dist[o[1]] <= dist[u])] or opts
            if not opts:
                break
            lab, u = rnd.choice(opts)
            if lab is not None:
                w.append(rnd.choice(bits(lab)))
            if len(w) > max_len:
                break
        if u in A.fin and accepts(A, w):
            out.append(w)
    return out


def closure_refutation(P, H: CNFA, sfts, words, max_configs=None, meta=None):
    """For each class word w (of H), decide exactly whether chain({w}) is inside H. On the first
    w where it is not, return (certificate text, info): an 'evadable' certificate for the
    automaton H against itself, i.e. a checked proof that H is not closed under the chain.
    (None, info) if every w passes."""
    info = {"tested": 0}
    for w in words:
        info["tested"] += 1
        ch = Chain(P, word_cnfa(w), sfts, max_configs)
        inv, cex = inclusion(ch.last, H)
        if inv is not None:
            continue
        xs = [cex]
        for i in range(len(sfts) - 1, 0, -1):    # trace back: u_{i-1} in T_i^{-1}(u_i) & B_{i-1}
            X = image(word_cnfa(xs[0]), invert_csft(sfts[i]), max_configs)[0]
            prev = some_word(intersect_cnfa(X, ch.langs[i], max_configs))
            if prev is None:
                info["trace_failed_at"] = i
                return None, info
            xs.insert(0, prev)
        text, err = evadable_certificate(P, H, sfts, w, xs, meta)
        if text is None:
            info["certificate_error"] = err
            return None, info
        info.update(witness_in_len=len(w), witness_out_len=len(cex))
        return text, info
    return None, info


# ============================================================================= emitted-CSFT check
def _flip_outcome(P: Partition, k: int):
    """Independent derivation of the class-level output of a flip on class k (same rules as
    check_wf): ("copy",), ("set", j) or ("word", (j1, j2, ...)); raises WFError."""
    flip = sfa.js_tables()["flip"]
    c = P.classes[k]
    moved = {}
    keys = sorted(flip)
    for lo, hi in c.iv:
        for cp in keys[bisect.bisect_left(keys, lo):bisect.bisect_right(keys, hi)]:
            moved[cp] = flip[cp]
    n_fixed = _size(c) - len(moved)
    words = set(moved.values())
    if any(len(v) > 1 for v in words):
        if len(words) != 1 or n_fixed:
            raise WFError(f"class {k}: multi-character flip is not uniform")
        return ("word", tuple(P.cls(ord(ch)) for ch in next(iter(words))))
    img_cls = {P.cls(ord(v)) for v in words} | ({k} if n_fixed else set())
    if len(img_cls) != 1:
        raise WFError(f"class {k}: flip image meets {len(img_cls)} classes")
    j = img_cls.pop()
    return ("copy",) if j == k else ("set", j)


def _paths(C: CSFT, n_orig: int):
    """Decompose C into paths between original states (< n_orig) through fresh chain states:
    a Counter of (src, guard, (outputs...), dst). Fresh states must lie on exactly one chain."""
    from collections import Counter
    indeg = [0] * len(C)
    for t in range(len(C)):
        for _, _, t2 in C.edges[t]:
            indeg[t2] += 1
    for m in range(n_orig, len(C)):
        if indeg[m] != 1 or len(C.edges[m]) != 1 or m in C.init or m in C.fin:
            raise WFError(f"fresh state {m} is not an interior chain state")
    out = Counter()
    for s in range(n_orig):
        for g, o, t in C.edges[s]:
            outs = [o]
            cur = t
            steps = 0
            while cur >= n_orig:
                g2, o2, nxt = C.edges[cur][0]
                if g2 is not None:
                    raise WFError("a chain continuation reads input")
                outs.append(o2)
                cur = nxt
                steps += 1
                if steps > len(C):
                    raise WFError("cycle through fresh states")
            out[(s, g, tuple(outs), cur)] += 1
    return out


def check_csft(P: Partition, kind: str, obj, C: CSFT) -> dict:
    """Independent check that the class transducer C written by the producer is exactly the
    class abstraction (alpha in ClassAbs.v) of the one-output expansion of the character stage
    `obj` ("sft": an sfa.SFT; "restrict": an SNFA, i.e. the identity on its language).

    Expected paths are derived from the character stage, the partition and the raw flip table:
    copy -> [C]; set S -> [S mask(S)]; string s -> [S {cls(c)} for c in s] ([N] if empty);
    flip on guard g -> per class k of g: [C] if the flip keeps k, [S {j}] if it maps k onto j,
    [S {j1}, S {j2}, ...] for a multi-character word; classes with the same output share one
    path whose guard is their union. C must have exactly these paths (as a multiset), the same
    initial and final states, and no other states than the original ones and chain interiors.
    Together with check_wf (the expansion meets wf) and ClassAbs.reflects_chain, this is the
    whole producer-side obligation of Proposition A."""
    from collections import Counter
    n = len(obj)
    exp = Counter()
    if kind == "restrict":
        init, fin = set(obj.start), set(obj.final)
        for s in range(n):
            for cs, t in obj.trans[s]:
                exp[(s, P.mask(cs), (("C",),), t)] += 1
            for t in obj.eps[s]:
                exp[(s, None, (("N",),), t)] += 1
    else:
        init, fin = set(obj.start), set(obj.final)
        for s in range(n):
            for guard, o, t in obj.trans[s]:
                g = None if guard is None else P.mask(guard)
                if o[0] == "copy":
                    exp[(s, g, (("C",),), t)] += 1
                elif o[0] == "set":
                    exp[(s, g, (("S", P.mask(o[1])),), t)] += 1
                elif o[0] == "str":
                    outs = tuple(("S", 1 << P.cls(ch)) for ch in o[1]) or (("N",),)
                    exp[(s, g, outs, t)] += 1
                elif o[0] == "flip":
                    if g is None:
                        raise WFError("flip without a guard")
                    groups = {}
                    for k in bits(g):
                        r = _flip_outcome(P, k)
                        outs = ((("C",),) if r[0] == "copy" else
                                (("S", 1 << r[1]),) if r[0] == "set" else
                                tuple(("S", 1 << j) for j in r[1]))
                        groups[outs] = groups.get(outs, 0) | (1 << k)
                    for outs, gm in groups.items():
                        exp[(s, gm, outs, t)] += 1
                else:
                    raise WFError(f"unknown output {o[0]}")
    if set(C.init) != init or set(C.fin) != fin:
        raise WFError("initial or final states differ")
    got = _paths(C, n)
    if got != exp:
        extra = got - exp
        missing = exp - got
        raise WFError(f"emitted transducer differs: {sum(extra.values())} unexpected and "
                      f"{sum(missing.values())} missing paths")
    return {"paths": sum(exp.values()), "fresh_states": len(C) - n}


# ============================================================================= character-level stages (PCC 2)
# The certificate carries the character transducers themselves; the checker computes the class
# transducers as alpha of them and decides the conditions of Proposition A
# (formal/theories/CharStage.v). These functions produce the character-level one-output
# expansion in exactly the edge order of csft_of / csft_restrict, so that the checker's alpha
# is the class transducer the chain was computed with (checked by char_projection_matches).

class CCSFT:
    """edges[t] = [(guard CharSet or None, guard mask or None, out, t')]; out is ('N',), ('C',),
    ('S', CharSet, mask), ('F', mask) (one-character flip into the class set) or ('FC',)
    (one-character flip, written as a class copy)."""
    __slots__ = ("init", "fin", "edges")

    def __init__(self, n=0):
        self.init, self.fin = set(), set()
        self.edges = [[] for _ in range(n)]

    def new(self) -> int:
        self.edges.append([])
        return len(self.edges) - 1

    def flat(self):
        return [(t, gc, g, o, t2) for t in range(len(self.edges)) for gc, g, o, t2 in self.edges[t]]


def _classes_cs(P: Partition, m: int) -> CharSet:
    return sfa.cs_or(*[P.classes[k] for k in bits(m)]) if m else CharSet([])


def ccsft_of(T: sfa.SFT, P: Partition) -> CCSFT:
    """Character-level one-output expansion of T (the counterpart of csft_of)."""
    out = CCSFT(len(T))
    out.init, out.fin = set(T.start), set(T.final)

    def chain(s, gc, g, chars, t):
        if not chars:
            out.edges[s].append((gc, g, ("N",), t))
            return
        cur = s
        for i, ch in enumerate(chars):
            nxt = t if i == len(chars) - 1 else out.new()
            first = i == 0
            out.edges[cur].append((gc if first else None, g if first else None,
                                   ("S", CharSet.of(ch), 1 << P.cls(ch)), nxt))
            cur = nxt

    for s in range(len(T)):
        for guard, o, t in T.trans[s]:
            g = None if guard is None else P.mask(guard)
            kind = o[0]
            if kind == "copy":
                out.edges[s].append((guard, g, ("C",), t))
            elif kind == "set":
                out.edges[s].append((guard, g, ("S", o[1], P.mask(o[1])), t))
            elif kind == "str":
                chain(s, guard, g, o[1], t)
            elif kind == "flip":
                groups = {}
                for k in bits(g):
                    w = _flip_word(P, k)
                    groups[w] = groups.get(w, 0) | (1 << k)
                for word, gm in groups.items():
                    gc = sfa.cs_and(guard, _classes_cs(P, gm))
                    if word == ("self",):
                        out.edges[s].append((gc, gm, ("FC",), t))
                    elif len(word) == 1:
                        out.edges[s].append((gc, gm, ("F", 1 << word[0]), t))
                    else:
                        strs = {v for k in bits(gm) for v in _flip_targets(P.classes[k]).values()}
                        if len(strs) != 1:
                            raise WFError("multi-character flip group writes several strings")
                        chain(s, gc, gm, strs.pop(), t)
            else:
                raise ValueError(kind)
    return out


def ccsft_restrict(K: sfa.SNFA, P: Partition) -> CCSFT:
    """Character-level identity on L(K) (the counterpart of csft_restrict)."""
    out = CCSFT(len(K))
    for s in range(len(K)):
        for cs, t in K.trans[s]:
            out.edges[s].append((cs, P.mask(cs), ("C",), t))
        for t in K.eps[s]:
            out.edges[s].append((None, None, ("N",), t))
    out.init, out.fin = set(K.start), set(K.final)
    return out


def char_projection_matches(CC: CCSFT, C: CSFT) -> bool:
    """alpha(CC) == C, edge for edge and in order (what the checker's alpha will compute)."""
    proj = {"N": lambda o: ("N",), "C": lambda o: ("C",), "S": lambda o: ("S", o[2]),
            "F": lambda o: ("S", o[1]), "FC": lambda o: ("C",)}
    a = [(t, g, proj[o[0]](o), t2) for t, _, g, o, t2 in CC.flat()]
    return a == C.flat() and CC.init == C.init and CC.fin == C.fin


def _cs_str(cs: CharSet) -> str:
    return ",".join(f"{lo}-{hi}" for lo, hi in cs.iv)


class Certificate2(Certificate):
    """A PCC 2 certificate: class-level automata plus character-level stages."""

    def __init__(self, P: Partition, meta: Optional[dict] = None):
        super().__init__(P, meta)
        self.lines[0] = "PCC 2"
        self.tables = [f"flip {k} {ord(v)}" for k, v in sorted(sfa.js_tables()["flip"].items())
                       if len(v) == 1]
        self._g, self._o, self._k = {}, {}, {}
        # Output 0 is reserved for N: the checker also checks the default kind (None, 0), which
        # must not be an unguarded flip (R5-1). The driver enforces this (MALFORMED otherwise).
        self._intern(self._o, "N", lambda i: f"out {i} N")

    def _intern(self, d, key, line):
        i = d.get(key)
        if i is None:
            i = d[key] = len(d)
            self.tables.append(line(i))
        return i

    def _kind(self, gc, g, o):
        gi = "-"
        if gc is not None:
            gi = self._intern(self._g, (tuple(gc.iv), g),
                              lambda i: f"guard {i} {_cs_str(gc)} {_iv_str(g)}")
        if o[0] == "S":
            os_ = f"S:{_cs_str(o[1])}:{_iv_str(o[2])}"
        elif o[0] == "F":
            os_ = f"F:{_iv_str(o[1])}"
        else:
            os_ = o[0]
        oi = self._intern(self._o, os_, lambda i: f"out {i} {os_}")
        return self._intern(self._k, (gi, oi), lambda i: f"kind {i} {gi} {oi}")

    def csft(self, name: str, CC: CCSFT):
        L = self.lines
        L.append(f"csft {name}")
        L.append("i " + " ".join(map(str, sorted(CC.init))))
        L.append("f " + " ".join(map(str, sorted(CC.fin))))
        for t, gc, g, o, t2 in CC.flat():
            L.append(f"t {t} {self._kind(gc, g, o)} {t2}")
        L.append("end")

    def cstage(self, name: str, tname: str, bname: str, mu, dead):
        L = self.lines
        L.append(f"cstage {name} {tname} {bname}")
        L.extend(f"m {a} {t} {r}" for a, t, r in mu)
        L.extend(f"d {a} {t}" for a, t in dead)
        L.append("end")

    def text(self) -> str:
        # tables after the class table, before the automata
        n_head = 1 + sum(1 for l in self.lines if l.startswith("meta ")) + 1 + sum(
            1 for l in self.lines if l.startswith("class "))
        return "\n".join(self.lines[:n_head] + self.tables + self.lines[n_head:]) + "\n"


def write_chars(chain: "Chain", cert: Certificate2, ccs, prefix="s") -> str:
    """Write a chain with character-level stages; ccs[i] must project onto chain.sfts[i]."""
    cert.nfa("A", chain.A)
    names = []
    for i, (CC, C) in enumerate(zip(ccs, chain.sfts)):
        if not char_projection_matches(CC, C):
            raise WFError(f"stage {i}: character expansion does not project onto the class stage")
        cert.csft(f"T{i}", CC)
        cert.nfa(f"B{i}", chain.langs[i + 1])
        cert.cstage(f"{prefix}{i}", f"T{i}", f"B{i}", chain.mus[i], chain.deads[i])
        names.append(f"{prefix}{i}")
    return ",".join(names) or "-"
