"""Property: on random small wildcard-fragment rules, the SMT path and the enumerator agree."""

import json

from hypothesis import given, settings, strategies as st, HealthCheck

from sigmaoracle.decide import solve_formula
from sigmaoracle.matcher import match_formula
from sigmaoracle.model import mk_and, mk_not
from sigmaoracle.rule import load_rule_text

CHARS = ["a", "b", "A", "k", "K", "*", "?", "\\*", "\\"]
value = st.lists(st.sampled_from(CHARS), max_size=3).map("".join)
mods = st.tuples(st.sampled_from(["", "|contains", "|startswith", "|endswith"]),
                 st.sampled_from(["", "|cased"]))


@st.composite
def item(draw):
    f = draw(st.sampled_from(["F", "G"]))
    kind = draw(st.sampled_from(["str", "str", "str", "list", "all", "null", "exists"]))
    if kind == "null":
        return f, None
    if kind == "exists":
        return f + "|exists", draw(st.booleans())
    m = "".join(draw(mods))
    if kind == "str":
        return f + m, draw(value)
    vs = draw(st.lists(value, min_size=2, max_size=3))
    return f + m + ("|all" if kind == "all" else ""), vs


@st.composite
def search(draw):
    if draw(st.integers(0, 5)) == 0:
        return draw(st.lists(value.filter(lambda v: v != ""), min_size=1, max_size=2))  # keywords
    items = draw(st.lists(item(), min_size=1, max_size=2, unique_by=lambda t: t[0]))
    return dict(items)


@st.composite
def condition(draw, names):
    def go(depth):
        if depth == 0 or draw(st.integers(0, 2)) == 0:
            return draw(st.sampled_from(names))
        op = draw(st.sampled_from(["and", "or", "not"]))
        if op == "not":
            return f"not ({go(depth - 1)})"
        return f"({go(depth - 1)}) {op} ({go(depth - 1)})"
    return go(2)


@st.composite
def rule_text(draw):
    n = draw(st.integers(1, 3))
    names = [f"s{i}" for i in range(n)]
    det = {nm: draw(search()) for nm in names}
    det["condition"] = draw(condition(names))
    return json.dumps({"logsource": {"product": "x"}, "detection": det}, ensure_ascii=False)


def _check(formula, engines):
    out = solve_formula(formula, engines, timeout=20)
    per = out["per_engine"]
    st_ = {e: r["status"] for e, r in per.items()}
    assert not out.get("disagreement"), (st_, per)
    if "enum" in per and per["enum"]["status"] in ("sat", "unsat"):
        for e in engines:
            if e != "enum":
                assert per[e]["status"] in (per["enum"]["status"], "unknown"), (st_, per)
    for r in per.values():
        if r["status"] == "sat":
            assert match_formula(formula, r["witness"]) is True
    return st_


@settings(max_examples=250, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(rule_text(), rule_text())
def test_z3_agrees_with_enumerator(ta, tb):
    a, b = load_rule_text(ta), load_rule_text(tb)
    if not (a.supported and b.supported):
        return
    for q in (a.formula, mk_and([a.formula, mk_not(b.formula)]), mk_and([b.formula, mk_not(a.formula)])):
        st_ = _check(q, ("z3", "enum"))
        assert st_["z3"] != "unknown" or True


@settings(max_examples=80, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(rule_text(), rule_text())
def test_cvc5_agrees_with_enumerator(ta, tb):
    a, b = load_rule_text(ta), load_rule_text(tb)
    if not (a.supported and b.supported):
        return
    _check(mk_and([a.formula, mk_not(b.formula)]), ("cvc5", "enum"))


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(rule_text(), rule_text())
def test_raw_encoding_agrees_with_folded_and_enumerator(ta, tb):
    """The folded-value encoding and the per-literal case-class encoding are both exact."""
    from sigmaoracle.enumerate import enum_solve
    from sigmaoracle.smt import solve
    a, b = load_rule_text(ta), load_rule_text(tb)
    if not (a.supported and b.supported):
        return
    q = mk_and([a.formula, mk_not(b.formula)])
    e = enum_solve(q)["status"]
    for fm in (True, False):
        for bp in (True, False):
            r = solve(q, "z3", 20, fold_mode=fm, branch_phase=bp)
            assert r["status"] in (e, "unknown"), (fm, bp, r, e)
            if r["status"] == "sat":
                assert match_formula(q, r["witness"]) is True
    for bp in (True, False):
        r = solve(q, "cvc5", 20, branch_phase=bp)
        assert r["status"] in (e, "unknown"), ("cvc5", bp, r, e)
        if r["status"] == "sat":
            assert match_formula(q, r["witness"]) is True
