"""Mixed numeric/string constraints on one field.

A literal fixes the numeric reading of every text it admits, and a numeric value has infinitely
many spellings. The randomized differential checks every UNSAT against an enumerated pool of
spellings through the independent matcher, and every SAT witness is replayed by the analysis.
"""
import itertools
import random

from ruleproof import matcher
from ruleproof.analyses import check, diff
from ruleproof.charset import _unicode_folds
from ruleproof.sigma import compile_rule, load_yaml_docs

NUMERIC_ALPHABET = set("0123456789+-.eE \t\n\r\f\v")


def test_case_folding_never_crosses_the_numeric_alphabet():
    canonical, groups = _unicode_folds()
    for c in NUMERIC_ALPHABET:
        key = canonical.get(ord(c), ord(c))
        assert {chr(m) for m in groups.get(key, [key])} <= NUMERIC_ALPHABET
    for point, key in canonical.items():
        assert (chr(point) in NUMERIC_ALPHABET) == (chr(key) in NUMERIC_ALPHABET)
        if chr(point) in NUMERIC_ALPHABET:
            assert {chr(point), chr(key)} <= {"e", "E"}


def _rule(items, condition="sel"):
    body = "".join(f"    {k}: {v}\n" for k, v in items)
    return compile_rule(load_yaml_docs("title: t\nlogsource: {product: w}\ndetection:\n"
                                       f"  sel:\n{body}  condition: {condition}\n")[0])


def test_rsac_examples_are_decided():
    a = _rule([("Size", "5")])
    b = _rule([("Size|gte", "5"), ("Size|lte", "5")])
    out = diff(a, b)
    assert out["verdict"] == "BROADENED"
    assert out["new_matches"]["witness"]["Size"] == "5.0"


POOL_VALUES = ["0", "1", "3", "4", "5", "6", "7", "10", "-2", "2.5", "5.5"]


def _pool():
    out = {"x", "", "abc", "5x", "e", "1e1", "5E0", " 5", "5 ", "+5", "05", "-0", ".5", "5."}
    for v in POOL_VALUES:
        out.update({v, v + ".0", v + ".00", "+" + v, "0" + v, v + "e0", v.upper() + "E0"})
    return sorted(out)


def test_randomized_mixed_constraints_against_enumeration():
    rng = random.Random(1414)
    pool = _pool()
    literals = ["'5'", "'5.0'", "'05'", "'x'", "'+5'", "'1e1'", "'10'", "'2.5'", "'*5*'", "'5*'", "'*0'"]
    ops = ["gt", "gte", "lt", "lte"]
    decided = 0
    for _ in range(600):
        terms, names = [], []
        for i in range(rng.randint(2, 4)):
            name = f"s{i}"
            if rng.random() < 0.5:
                terms.append((name, f"F|{rng.choice(ops)}", rng.choice(["3", "5", "7", "2.5", "-1"])))
            else:
                vals = rng.sample(literals, rng.randint(1, 2))
                terms.append((name, "F", "[" + ", ".join(vals) + "]"))
            names.append(name if rng.random() < 0.7 else f"not {name}")
        det = "".join(f"  {n}:\n    {k}: {v}\n" for n, k, v in terms)
        doc = load_yaml_docs("title: t\nlogsource: {product: w}\ndetection:\n" + det +
                             f"  condition: {' and '.join(names)}\n")[0]
        r = compile_rule(doc)
        out = check(r)["rule_satisfiable"]
        if out["status"] == "SAT":
            assert matcher.evaluate(doc, out["witness"]) is True
            decided += 1
        elif out["status"] == "UNSAT":
            decided += 1
            for text in itertools.chain(pool, [None]):
                event = {} if text is None else {"F": text}
                assert matcher.evaluate(doc, event) is not True, (doc["detection"], event)
    assert decided >= 590, decided
