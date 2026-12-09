"""Exact emptiness / witness search for  L(P1) ∩ ... ∩ L(Pk) ∩ ¬L(N1) ∩ ... ∩ ¬L(Nm).

Each automaton is determinised lazily (subset construction on the fly, memoised per NFA across
queries), so complements are exact: a negative automaton "accepts" iff its *subset* contains
its accept state. All negatives are first merged into one union NFA, because
¬N1 ∧ ... ∧ ¬Nm = ¬(N1 ∪ ... ∪ Nm); this keeps the product tuple at k+1 components.
The product is searched best-first (fewest characters still needed by the slowest positive
automaton, a lower bound computed on the NFA graph) over one representative character per
elementary interval of the partition induced by every CharSet in the query (charset.elementary_reps),
which is exact because characters in one elementary interval are indistinguishable to every
automaton in the query.

The search is complete: every reachable product state is eventually expanded unless the
budget runs out, so UNSAT is exact; SAT witnesses are short but not guaranteed shortest.
Product states from which some positive automaton can no longer reach acceptance are pruned.

Returns ("SAT", witness), ("UNSAT", None), or ("UNKNOWN", reason)
when the explored product exceeds `max_states` (a resource control, never a guess).
"""
import heapq
from . import ablation
from .charset import elementary_reps
from .regex import NFA

DEFAULT_MAX_STATES = 50_000


class _LazyDFA:
    """Memoised subset construction for one NFA. States are small ints; 0 is the empty set.

    Every subset containing a universal NFA state (see `_universal_states`) accepts every
    remaining suffix, so all such subsets denote the same residual language. They are
    interned as one canonical state `univ`. This is the only state merging performed and it
    preserves the language of every DFA state."""
    __slots__ = ("nfa", "ids", "sets", "delta", "acc", "start_id", "dist", "h", "soft", "universal", "univ")

    def __init__(self, nfa):
        self.nfa = nfa
        self.ids = {frozenset(): 0}
        self.sets = [frozenset()]
        self.delta = {}
        self.acc = {}
        self.soft = any(nfa.soft_eol)
        self.dist = _dist_to_accept(nfa)
        self.universal = _universal_states(nfa)
        self.univ = None
        self.h = [INF]
        self.start_id = self._intern(nfa.closure({nfa.start}, True, False))

    def _intern(self, S):
        if self.universal and not self.universal.isdisjoint(S):
            if self.univ is not None:
                return self.univ
            S = self.nfa._single_closure(min(self.universal & S), (False, False, False))
            if S in self.ids:
                self.univ = self.ids[S]
                return self.univ
        i = self.ids.get(S)
        if i is None:
            i = len(self.sets)
            self.ids[S] = i
            self.sets.append(S)
            self.h.append(min((self.dist[s] for s in S), default=INF))
            if self.univ is None and self.universal and not self.universal.isdisjoint(S):
                self.univ = i
        return i

    def step(self, i, ch):
        key = (i, ch)
        j = self.delta.get(key)
        if j is None:
            n = self.nfa
            j = self._intern(n.closure(n.step(self.sets[i], ch), False, False)) if i else 0
            self.delta[key] = j
        return j

    def accepting(self, i, at_start):
        key = (i, at_start)
        r = self.acc.get(key)
        if r is None:
            r = self.nfa.accept in self.nfa.closure(self.sets[i], at_start, True)
            self.acc[key] = r
        return r

    def accepts_final_newline(self, i, at_start):
        if not self.soft:
            return self.accepting(self.step(i, "\n"), False)
        key = (i, at_start, "\n")
        if key not in self.acc:
            nfa = self.nfa
            before = nfa.closure(self.sets[i], at_start, False, True)
            after = nfa.closure(nfa.step(before, "\n"), False, True)
            self.acc[key] = nfa.accept in after
        return self.acc[key]


INF = float("inf")


def _universal_states(nfa):
    """NFA states from which every string is accepted, by a sufficient syntactic criterion.

    W is the greatest set of states whose plain epsilon closure contains the accept state and
    some state with a full-alphabet transition into W. Each state in W accepts the empty
    string, and for every character its closure has a successor in W, so by induction it
    accepts every string. Assertion edges only enlarge closures in the product, so acceptance
    at the end and before a final newline cannot be lost. Patterns with a trailing '*', or
    '.*' under dotall, have such states. Each refinement round is linear in the NFA size."""
    from .charset import MAXCP
    if ablation.off("universal"):
        return frozenset()
    full = ((0, MAXCP),)
    n = len(nfa.trans)
    reverse_eps = [[] for _ in range(n)]
    for s in range(n):
        for t in nfa.eps[s]:
            reverse_eps[t].append(s)

    def eps_ancestors(targets):
        seen = set(targets)
        stack = list(targets)
        while stack:
            for u in reverse_eps[stack.pop()]:
                if u not in seen:
                    seen.add(u)
                    stack.append(u)
        return seen

    looping = [(s, t) for s in range(n) for cs, t in nfa.trans[s] if cs.iv == full]
    if not looping:
        return frozenset()
    candidates = eps_ancestors([nfa.accept])
    alive = candidates
    while True:
        sources = [s for s, t in looping if t in alive]
        refined = candidates & eps_ancestors(sources)
        if refined == alive:
            return frozenset(alive)
        alive = refined


def _dist_to_accept(nfa):
    """Lower bound on characters needed to reach accept from each NFA state (0-1 BFS on the
    reversed graph; epsilon and assertion edges cost 0, character edges cost 1)."""
    n = len(nfa.trans)
    rev = [[] for _ in range(n)]
    for s in range(n):
        for t in nfa.eps[s] + nfa.bol[s] + nfa.eol[s] + nfa.soft_eol[s]:
            rev[t].append((s, 0))
        for _, t in nfa.trans[s]:
            rev[t].append((s, 1))
    dist = [INF] * n
    from collections import deque
    dq = deque([nfa.accept])
    dist[nfa.accept] = 0
    while dq:
        u = dq.popleft()
        for v, w in rev[u]:
            nd = dist[u] + w
            if nd < dist[v]:
                dist[v] = nd
                (dq.appendleft if w == 0 else dq.append)(v)
    return dist


_DFA: dict = {}
_UNION: dict = {}


def _dfa(nfa):
    d = _DFA.get(nfa)
    if d is None:
        d = _DFA[nfa] = _LazyDFA(nfa)
    return d


def union_nfa(nfas):
    """One NFA for L(N1) ∪ ... ∪ L(Nm) (fresh start/accept joined by epsilon edges)."""
    nfas = sorted(set(nfas), key=id)
    if len(nfas) == 1:
        return nfas[0]
    key = tuple(id(n) for n in nfas)
    u = _UNION.get(key)
    if u is not None and u[1] == nfas:
        return u[0]
    out = NFA()
    s0 = out.new()
    acc_targets = []
    for n in nfas:
        off = len(out.trans)
        for _ in range(len(n.trans)):
            out.new()
        for s in range(len(n.trans)):
            out.trans[off + s] = [(cs, t + off) for cs, t in n.trans[s]]
            out.eps[off + s] = [t + off for t in n.eps[s]]
            out.bol[off + s] = [t + off for t in n.bol[s]]
            out.eol[off + s] = [t + off for t in n.eol[s]]
            out.soft_eol[off + s] = [t + off for t in n.soft_eol[s]]
        out.eps[s0].append(n.start + off)
        acc_targets.append(n.accept + off)
    a = out.new()
    for t in acc_targets:
        out.eps[t].append(a)
    out.start, out.accept = s0, a
    _UNION[key] = (out, nfas)
    return out


def search(pos, neg, max_states=DEFAULT_MAX_STATES, *, expired=lambda: False):
    """Decide emptiness of the intersection; see the module docstring."""
    pos = list(dict.fromkeys(pos))
    if len(pos) > 1:
        # A conjunction is empty when any sub-conjunction is. Each positive with all the
        # negatives is a small product; a refutation there is exact for the whole query.
        for p in pos:
            status, _ = _search([p], neg, max_states, expired=expired)
            if status == "UNSAT":
                return "UNSAT", None
            if status == "UNKNOWN":
                break
    return _search(pos, neg, max_states, expired=expired)


def _search(pos, neg, max_states=DEFAULT_MAX_STATES, *, expired=lambda: False):
    if expired():
        return "UNKNOWN", "timeout"
    if max_states < 1:
        return "UNKNOWN", f"budget: product exceeded {max_states} states"
    pos = list(dict.fromkeys(pos))
    neg = list(neg)
    if not pos and not neg:
        return "SAT", ""
    autos = pos + ([union_nfa(neg)] if neg else [])
    k = len(pos)
    reps = elementary_reps(cs for a in autos for cs in a.charsets())
    dfas = [_dfa(a) for a in autos]
    has_soft_end = any(d.soft for d in dfas)

    def accepting(state, at_start):
        for i, (d, s) in enumerate(zip(dfas, state)):
            if d.accepting(s, at_start) != (i < k):
                return False
        return True

    def hval(state):
        # The sum of the positive automata's remaining distances orders the frontier. It is
        # not a lower bound, so witnesses need not be shortest; completeness only needs every
        # reachable state to be expanded eventually, and pruning below is exact.
        h = 0
        for d, s in zip(dfas[:k], state):
            h += d.h[s]
        return h

    def witness(parent, ch):
        out = [ch]
        while seen[parent] is not None:
            parent, previous = seen[parent]
            out.append(previous)
        return "SAT", "".join(reversed(out))

    initial = tuple(d.start_id for d in dfas)
    if hval(initial) == INF:
        return "UNSAT", None
    negative = dfas[-1] if neg else None
    if negative is not None and negative.univ is not None and initial[-1] == negative.univ:
        return "UNSAT", None          # every string is excluded
    if accepting(initial, True):
        return "SAT", ""
    start = (initial, has_soft_end)
    seen = {start: None}
    tick = 0
    heap = [(hval(initial), 0, tick, start)]
    while heap:
        if expired():
            return "UNKNOWN", "timeout"
        _, g, _, cur = heapq.heappop(heap)
        states, at_start = cur
        for ch in reps:
            is_final_newline = has_soft_end and ch == "\n"
            if is_final_newline and all(d.accepts_final_newline(s, at_start) == (i < k)
                                        for i, (d, s) in enumerate(zip(dfas, states))):
                return witness(cur, ch)
            nxt = []
            for i, (d, s) in enumerate(zip(dfas, states)):
                t = d.step(s, ch)
                if i < k and d.h[t] == INF:      # a positive automaton can never accept -> prune
                    break
                if i >= k and t == d.univ:        # the excluded language now contains every suffix
                    break
                nxt.append(t)
            else:
                nxt = tuple(nxt)
                node = (nxt, False)
                if node in seen:
                    if not is_final_newline and accepting(nxt, False):
                        return witness(cur, ch)
                    continue
                if len(seen) >= max_states:
                    return "UNKNOWN", f"budget: product exceeded {max_states} states"
                seen[node] = (cur, ch)
                # A negative dollar assertion can reject a newline-ending witness even
                # when the subset without before-final-newline assertions would accept it.
                if not is_final_newline and accepting(nxt, False):
                    return witness(cur, ch)
                # Acceptance can depend on the final edge, so deduplication must never
                # skip the ordinary acceptance check for a later non-newline arrival.
                tick += 1
                heapq.heappush(heap, (hval(nxt), g + 1, tick, node))
    return "UNSAT", None
