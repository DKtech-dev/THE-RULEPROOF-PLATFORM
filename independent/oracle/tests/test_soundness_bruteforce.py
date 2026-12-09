"""UNSAT soundness for non-wildcard atoms (regex, cidr, numeric, mixed case):
if a concrete event from a small pool satisfies the query (per the matcher), no SMT
configuration may answer `unsat`; every SMT witness must satisfy the matcher."""

import itertools
import json

from hypothesis import given, settings, strategies as st, HealthCheck

from sigmaoracle.matcher import match_formula
from sigmaoracle.model import mk_and, mk_not
from sigmaoracle.rule import load_rule_text
from sigmaoracle.smt import solve

POOL = [None, "", "a", "A", "ab", "AB", "abc\n", "10.0.0.1", "10.1.2.3", "192.168.0.1", "5", "-3",
        "5.5", "0", "+5", "x5", "k", "K", "-a", "/a"]

ITEMS = [
    ("|re", ["^a", "b$", "^[a-c]+\\Z", "\\d", "(^|-)a", "a|5"]),
    ("|re|i", ["^a", "B"]),
    ("|cidr", ["10.0.0.0/8", "192.168.0.0/16"]),
    ("|gt", [0, 4, -5]),
    ("|lte", [5, 0]),
    ("|cased", ["a", "A*", "*b"]),
    ("", ["a*", "k", "?", "5"]),
    ("|contains", ["b", "0."]),
    ("|windash", ["-a"]),
    ("|exists", [True, False]),
]


@st.composite
def search(draw):
    n = draw(st.integers(1, 2))
    d = {}
    for _ in range(n):
        f = draw(st.sampled_from(["F", "G"]))
        mod, vals = draw(st.sampled_from(ITEMS))
        d[f + mod] = draw(st.sampled_from(vals))
    return d


@st.composite
def rule_text(draw):
    names = ["s0", "s1"]
    det = {nm: draw(search()) for nm in names}
    det["condition"] = draw(st.sampled_from(["s0", "s0 and s1", "s0 or s1", "s0 and not s1",
                                             "not s0 and not s1", "not (s0 or s1)"]))
    return json.dumps({"logsource": {"p": "x"}, "detection": det})


def brute(q):
    for f, g in itertools.product(POOL + ["__absent__"], repeat=2):
        ev = {}
        if f != "__absent__":
            ev["F"] = f
        if g != "__absent__":
            ev["G"] = g
        if match_formula(q, ev) is True:
            return ev
    return None


@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(rule_text(), rule_text())
def test_no_false_unsat(ta, tb):
    a, b = load_rule_text(ta), load_rule_text(tb)
    if not (a.supported and b.supported):
        return
    for q in (mk_and([a.formula, mk_not(b.formula)]), mk_and([a.formula, b.formula])):
        ev = brute(q)
        for engine in ("z3", "cvc5"):
            for bp in (True, False):
                r = solve(q, engine, 10, branch_phase=bp)
                if r["status"] == "sat":
                    assert match_formula(q, r["witness"]) is True
                if ev is not None:
                    assert r["status"] != "unsat", (engine, bp, ev, ta, tb)
