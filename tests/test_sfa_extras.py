"""Automata utilities added for the research extension, checked against brute force."""
import itertools
import random

import pytest

from ruleproof import sfa
from ruleproof.charset import CharSet

ALPHA = "ab-"


def lang(m, n=5):
    return {"".join(w) for k in range(n + 1) for w in itertools.product(ALPHA, repeat=k)
            if m.accepts("".join(w))}


def rand_nfa(rnd, n=4):
    m = sfa.SNFA()
    for _ in range(n):
        m.new()
    for s in range(n):
        for _ in range(rnd.randint(0, 3)):
            m.add(s, CharSet.of("".join(rnd.sample(ALPHA, rnd.randint(1, 2)))), rnd.randrange(n))
        if rnd.random() < 0.2:
            m.add_eps(s, rnd.randrange(n))
    m.start = {0}
    m.final = {s for s in range(n) if rnd.random() < 0.4}
    return m


@pytest.mark.parametrize("seed", range(40))
def test_included_shortest_reduce_minimize(seed):
    rnd = random.Random(seed)
    a, b = rand_nfa(rnd), rand_nfa(rnd)
    A, B = lang(a), lang(b)
    ok, w = sfa.included(a, b)
    ok2, w2 = sfa.included_antichain(a, b)
    assert ok == ok2
    if not ok2:
        assert a.accepts(w2) and not b.accepts(w2)
    diff = sorted(A - B, key=lambda x: (len(x), x))
    if ok:
        assert not diff
    else:
        assert a.accepts(w) and not b.accepts(w)
        if diff:
            assert len(w) <= len(diff[0])
    sw = sfa.shortest_word(a)
    if A:
        assert sw is not None and a.accepts(sw) and len(sw) == min(len(x) for x in A)
    assert lang(sfa.reduce(a)) == A
    assert lang(sfa.minimize(a)) == A


def test_minimize_all_accepting():
    m = sfa.any_string()
    d = sfa.minimize(m)
    assert d.accepts("") and d.accepts("abc") and len(d) == 1


@pytest.mark.parametrize("seed", range(20))
def test_random_word_is_a_member(seed):
    rnd = random.Random(seed)
    m = rand_nfa(rnd)
    for _ in range(20):
        w = sfa.random_word(m, rnd, max_len=20)
        if w is not None:
            assert m.accepts(w)


@pytest.mark.parametrize("seed", range(20))
def test_compact_and_budget(seed):
    rnd = random.Random(100 + seed)
    a = rand_nfa(rnd, n=6)
    A = lang(a)
    assert lang(sfa.compact(a)) == A
    assert lang(sfa.compact(a, max_dfa_states=1)) == A          # falls back to a reduced NFA
    d = sfa.determinize(a)
    assert lang(sfa.minimize(d)) == A                            # minimize accepts a DFA
    if len(d) > 2:
        with pytest.raises(sfa.DFABudget):
            sfa.determinize(a, max_states=1)
