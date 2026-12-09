"""Regression: the SFA bridge must honour ``$`` before a final newline wherever the assertion
occurs in the pattern (found in RULEPROOF INFINITY while validating backend dialects).

Before the fix, ``sfa.from_rp_nfa`` added the soft end-of-line transition only when the NFA's
accept state was reachable *before* the newline. With search padding (``.*`` after the pattern)
the newline is consumed by the padding, so ``ab$`` padded rejected ``"ab\\n"``, while RuleProof's
own engine (``regex.NFA.accepts``) and Python ``re.search`` accept it.
"""
import random
import re

from ruleproof import sfa
from ruleproof.charset import CharSet
from ruleproof.regex import build_nfa, parse_regex

ANY = ("rep", ("set", CharSet.any()), 0, None)


def _both(p):
    ast = parse_regex(p)
    return [build_nfa(("cat", [ANY, ast, ANY])), build_nfa(ast)]


def test_dollar_before_final_newline_under_search_padding():
    padded = sfa.from_rp_nfa(_both("ab$")[0])
    for s, want in [("ab", True), ("ab\n", True), ("xab\n", True), ("ab\nc", False),
                    ("ab\n\n", False), ("\n", False)]:
        assert padded.accepts(s) is want, s
        assert (re.search("ab$", s) is not None) is want


def test_bridge_equals_engine_differential():
    rnd = random.Random(20261205)
    atoms = ["a", "b", "\n", "$", "^", r"\A", r"\Z", ".", "[ab]", r"\n?", "a*", "(a|$)",
             "($|b)?", r"\s"]
    checked = 0
    for _ in range(600):
        p = "".join(rnd.choice(atoms) for _ in range(rnd.randint(1, 5)))
        try:
            nfas = _both(p)
        except Exception:
            continue
        for n in nfas:
            m = sfa.from_rp_nfa(n)
            for _ in range(20):
                s = "".join(rnd.choice("ab\nc") for _ in range(rnd.randint(0, 5)))
                assert n.accepts(s) == m.accepts(s), (p, s)
                checked += 1
    assert checked > 10000
