"""Solver encodings of the IR agree with direct evaluation on concrete strings."""

import pytest
from hypothesis import given, settings, strategies as st

from sigmaoracle import numeric
from sigmaoracle.matcher import wildcard_match, is_ambiguous_number
from sigmaoracle.smt import BACKENDS, wildcard_ir
from sigmaoracle import wildcard as W

SYM = st.sampled_from(["a", "A", "k", "K", "K", "*", "?", "\\*", "ß", "ẞ", "-"])
VAL = st.text(alphabet=st.sampled_from(["a", "A", "k", "K", "K", "*", "ß", "ẞ", "-", "z"]), max_size=5)


def member(engine, node, s):
    B = BACKENDS[engine](5000)
    v = B.str_var("v")
    if engine == "z3":
        import z3
        B.add(v == z3.StringVal(s))
    else:
        B.add(B.tm.mkTerm(B.K.EQUAL, v, B._esc(s)))
    B.add(B.in_re(v, node))
    r = B.check()
    assert r in ("sat", "unsat")
    return r == "sat"


@pytest.mark.parametrize("engine", ["z3", "cvc5"])
@settings(max_examples=60, deadline=None)
@given(st.lists(SYM, max_size=4).map("".join), st.booleans(), st.lists(VAL, min_size=1, max_size=4))
def test_wildcard_encoding(engine, pat, cased, vals):
    p = W.parse(pat)
    node = wildcard_ir(p, cased)
    for v in vals:
        assert member(engine, node, v) == wildcard_match(p, v, cased), (pat, cased, v)


@pytest.mark.parametrize("engine", ["z3", "cvc5"])
def test_ambiguous_language_encoding(engine):
    U = numeric.ambiguous_language()
    for s in ["5", "-5", "0.5", "+5", "05", "1e3", "abc", "", "inf", "INF", "٥", "nan", "x9", "-"]:
        assert member(engine, U, s) == is_ambiguous_number(s), s
