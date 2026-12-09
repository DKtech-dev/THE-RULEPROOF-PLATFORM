"""Numeric witnesses are plain decimals: an exponent spelling such as `95e-1` has no numeric
reading fixed by the Sigma specification, so backends may treat it as a string."""
import re
from decimal import Decimal
from fractions import Fraction

from ruleproof.analyses import check
from ruleproof.sigma import compile_rule, load_yaml_docs
from ruleproof.solver import _fmt_num

PLAIN = re.compile(r"-?[0-9]+(\.[0-9]*[1-9])?")


def test_fmt_num_is_plain_and_exact():
    for v in (Fraction(19, 2), Fraction(-1, 20), Fraction(5), Fraction(-3, 8), Fraction(1, 1024),
              Fraction(0), Fraction(-10), Fraction(25, 4)):
        s = _fmt_num(v)
        assert PLAIN.fullmatch(s), s
        assert Fraction(Decimal(s)) == v


def test_open_interval_witness_is_plain_decimal():
    doc = load_yaml_docs("title: t\nlogsource: {product: windows}\ndetection:\n  sel:\n"
                         "    Size|gt: 9\n    Size|lt: 10\n  condition: sel\n")[0]
    out = check(compile_rule(doc))
    w = out["rule_satisfiable"]["witness"]["Size"]
    assert out["rule_satisfiable"]["status"] == "SAT" and PLAIN.fullmatch(w), w
    assert 9 < Decimal(w) < 10


def test_non_ascii_witness_prefers_the_fold_canonical_character():
    # Greek capital Mu (U+039C) folds to mu (U+03BC); the micro sign (U+00B5) folds there too.
    # The witness should be mu, which simple lower-casing backends (RSigma 0.28) also match.
    doc = load_yaml_docs("title: t\nlogsource: {product: windows}\ndetection:\n  sel:\n"
                         "    F|contains: \"\\u039c\"\n  condition: sel\n")[0]
    w = check(compile_rule(doc))["rule_satisfiable"]["witness"]["F"]
    assert w == "\u03bc", ascii(w)
