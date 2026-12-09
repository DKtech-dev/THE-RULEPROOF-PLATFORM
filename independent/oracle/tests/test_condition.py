import pytest

from sigmaoracle.model import atoms_of
from helpers import rule, sup


def fields(r):
    return sorted({a.field for a in atoms_of(r.formula)})


def test_them_and_underscore():
    r = sup("""
    sel1: {A: x}
    sel2: {B: x}
    _hidden: {C: x}
    condition: 1 of them
    """)
    assert fields(r) == ["A", "B"]
    r = sup("""
    sel1: {A: x}
    _sel2: {B: x}
    condition: all of *
    """)
    assert fields(r) == ["A"]
    r = sup("""
    sel1: {A: x}
    _sel2: {B: x}
    condition: 1 of _*
    """)
    assert fields(r) == ["B"]


def test_precedence():
    r = sup("""
    a: {A: x}
    b: {B: x}
    c: {C: x}
    condition: not a and b or c
    """)
    f = r.formula
    assert f[0] == "or" and f[1][0][0] == "and" and f[1][0][1][0][0] == "not"


def test_condition_list_is_disjunction():
    r = sup("""
    a: {A: x}
    b: {B: x}
    condition:
      - a
      - b
    """)
    assert r.formula[0] == "or"


@pytest.mark.parametrize("cond", ["a AND b", "2 of a*", "a | count() > 5", "a near b", "a*",
                                  "a and", "(a", "missing", "1 of zz*", "Not a", "a | b"])
def test_unsupported_conditions(cond):
    r = rule(f"""
    a: {{A: x}}
    b: {{B: x}}
    condition: {cond}
    """)
    assert not r.supported


def test_timeframe_unsupported():
    r = rule("""
    a: {A: x}
    timeframe: 5m
    condition: a
    """)
    assert not r.supported
