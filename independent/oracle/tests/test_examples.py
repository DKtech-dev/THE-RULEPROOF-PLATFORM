"""Hand-proved relations.  Each docstring/comment gives the proof; every engine that supports
the fragment must agree, and every SAT witness is re-checked by the matcher inside the engine."""

import pytest

from sigmaoracle.decide import relation, check_sat
from sigmaoracle.matcher import match
from helpers import sup

SMT = ("z3", "cvc5")
ALL = ("z3", "cvc5", "enum")


def rel(a, b, engines):
    out = relation(sup(a), sup(b), engines, timeout=20)
    return out


def dirs(out):
    return out["directions"]["A_and_not_B"]["status"], out["directions"]["B_and_not_A"]["status"]


def assert_no_disagreement(out):
    for d in out["directions"].values():
        assert not d.get("disagreement"), d


@pytest.mark.parametrize("engines", [("z3",), ("cvc5",), ("enum",)])
def test_contains_subsumption(engines):
    # every value containing "abc" contains "ab"; "ab" itself does not contain "abc".
    out = rel("s: {F|contains: abc}\ncondition: s", "s: {F|contains: ab}\ncondition: s", engines)
    assert dirs(out) == ("unsat", "sat")
    assert out["relation"] == "A_strictly_narrower_than_B"


@pytest.mark.parametrize("engines", [("z3",), ("cvc5",), ("enum",)])
def test_wildcard_vs_startswith_case_insensitive(engines):
    # 'a*' and startswith 'A' denote the same set under default case-insensitivity.
    out = rel("s: {F: 'a*'}\ncondition: s", "s: {F|startswith: 'A'}\ncondition: s", engines)
    assert out["relation"] == "equivalent"


@pytest.mark.parametrize("engines", [("z3",), ("cvc5",), ("enum",)])
def test_cased_narrower(engines):
    # cased 'a*' excludes "A"; default startswith 'a' includes every cased match.
    out = rel("s: {F|cased: 'a*'}\ncondition: s", "s: {F|startswith: a}\ncondition: s", engines)
    assert dirs(out) == ("unsat", "sat")
    w = out["directions"]["B_and_not_A"]["witness"]
    assert w["F"][0] != "a"


@pytest.mark.parametrize("engines", [("z3",), ("cvc5",), ("enum",)])
def test_keyword_broader_than_field(engines):
    # a keyword can be satisfied by any field; F|contains only by F.
    out = rel("k:\n  - foo\ncondition: k", "s: {F|contains: foo}\ncondition: s", engines)
    assert dirs(out) == ("sat", "unsat")


@pytest.mark.parametrize("engines", [("z3",), ("cvc5",), ("enum",)])
def test_null_vs_exists(engines):
    # null matches missing or explicit null; exists:false matches only missing.
    out = rel("s: {F: null}\ncondition: s", "s: {F|exists: false}\ncondition: s", engines)
    assert dirs(out) == ("sat", "unsat")
    assert out["directions"]["A_and_not_B"]["witness"] == {"F": None}
    # not null == present with a string; exists:true also admits explicit null.
    out = rel("s: {F: null}\ncondition: not s", "s: {F|exists: true}\ncondition: s", engines)
    assert dirs(out) == ("unsat", "sat")


@pytest.mark.parametrize("engines", [("z3",), ("cvc5",), ("enum",)])
def test_kelvin_sign(engines):
    # 'k' is case-equivalent to U+212A KELVIN SIGN (fold -> 'k'), which is neither 'k' nor 'K'.
    r = sup("s: {F: k}\nc1: {F|cased: k}\nc2: {F|cased: K}\ncondition: s and not c1 and not c2")
    out = check_sat(r, engines, 20)
    assert out["status"] == "sat" and out["witness"]["F"] == "\u212a"


@pytest.mark.parametrize("engines", [("z3",), ("cvc5",), ("enum",)])
def test_length_preserving_fold(engines):
    # 'ss' never matches the single code point 'ß' and vice versa: lengths differ.
    out = rel("s: {F: ss}\ncondition: s", "s: {F: '\u00df'}\ncondition: s", engines)
    assert out["overlap"] == "disjoint"


@pytest.mark.parametrize("engines", [("z3",), ("cvc5",), ("enum",)])
def test_question_mark_length(engines):
    # '??' = exactly two code points; '*' with contains '' = any string.
    out = rel("s: {F: '??'}\ncondition: s", "s: {F: '?*?'}\ncondition: s", engines)
    assert dirs(out) == ("unsat", "sat")


@pytest.mark.parametrize("engines", [SMT])
def test_windash_equals_explicit_list(engines):
    out = rel("s: {F|windash: '-a'}\ncondition: s",
              "s: {F: ['-a', '/a', '\u2013a', '\u2014a', '\u2015a']}\ncondition: s", engines)
    assert out["relation"] == "equivalent"


@pytest.mark.parametrize("engines", [SMT])
def test_numeric(engines):
    # x > 5 does not imply x >= 6 (5.5); x >= 6 implies x > 5.
    out = rel("s: {F|gt: 5}\ncondition: s", "s: {F|gte: 6}\ncondition: s", engines)
    assert dirs(out) == ("sat", "unsat")
    w = out["directions"]["A_and_not_B"]["witness"]["F"]
    from decimal import Decimal
    assert Decimal(5) < Decimal(w) < Decimal(6)
    # x < 0 vs x <= -1: -0.5
    out = rel("s: {F|lt: 0}\ncondition: s", "s: {F|lte: -1}\ncondition: s", engines)
    assert dirs(out) == ("sat", "unsat")


@pytest.mark.parametrize("engine", ["z3", "cvc5"])
def test_numeric_ambiguity_is_unknown(engine):
    # A value that is > 5 but not canonical can only be an ambiguous spelling ("+6", "6e0"...).
    r = sup("s: {F|gt: 5}\nc: {F|re: '^-?(0|[1-9][0-9]*)(\\.[0-9]+)?\\Z'}\ncondition: s and not c")
    out = check_sat(r, (engine,), 20)
    assert out["status"] == "unknown"


@pytest.mark.parametrize("engines", [SMT])
def test_cidr(engines):
    out = rel("s: {IP|cidr: 10.0.0.0/8}\ncondition: s", "s: {IP|startswith: '10.'}\ncondition: s", engines)
    assert dirs(out) == ("unsat", "sat")
    out = rel("s: {IP|cidr: 10.0.0.0/8}\ncondition: s",
              "s: {IP|cidr: 10.1.0.0/16}\ncondition: s", engines)
    assert dirs(out) == ("sat", "unsat")


@pytest.mark.parametrize("engines", [SMT])
def test_regex_dollar_final_newline(engines):
    # Python: '^abc$' also matches "abc\n"; cased equality does not.
    out = rel("s: {F|re: '^abc$'}\ncondition: s", "s: {F|cased: abc}\ncondition: s", engines)
    assert dirs(out) == ("sat", "unsat")
    assert out["directions"]["A_and_not_B"]["witness"]["F"] == "abc\n"
    out = rel("s: {F|re: '^abc\\Z'}\ncondition: s", "s: {F|cased: abc}\ncondition: s", engines)
    assert out["relation"] == "equivalent"


@pytest.mark.parametrize("engines", [SMT])
def test_regex_ascii_ignorecase_vs_fold(engines):
    # re|i is ASCII-only case-insensitive; default Sigma equality folds the Kelvin sign too.
    out = rel("s: {F|re|i: '^k\\Z'}\ncondition: s", "s: {F: k}\ncondition: s", engines)
    assert dirs(out) == ("unsat", "sat")
    assert out["directions"]["B_and_not_A"]["witness"]["F"] == "\u212a"


@pytest.mark.parametrize("engines", [SMT])
def test_regex_search_semantics(engines):
    # unanchored regex = search: 'b' matches "abc"; same as contains b (cased).
    out = rel("s: {F|re: 'b'}\ncondition: s", "s: {F|contains|cased: b}\ncondition: s", engines)
    assert out["relation"] == "equivalent"
    out = rel("s: {F|re: '(^|\\\\)cmd\\.exe$'}\ncondition: s",
              "s: {F|re: 'cmd\\.exe'}\ncondition: s", engines)
    assert dirs(out) == ("unsat", "sat")


def test_code_point_limit_abstains():
    # The literal U+30000 cannot be represented in SMT-LIB strings: UNSAT must not be claimed.
    r = sup("s: {F|cased: '\U00030000'}\ncondition: s")
    for e in SMT:
        assert check_sat(r, (e,), 10)["status"] == "unknown"
    assert check_sat(r, ("enum",), 10)["status"] == "sat"


def test_logsource_differs():
    from helpers import rule
    a = rule("s: {F: x}\ncondition: s", "product: windows")
    b = rule("s: {F: x}\ncondition: s", "product: linux")
    out = relation(a, b, ("z3",), 10)
    assert out["status"] == "logsource-differs" and out["relation"] is None
    assert out["detection_relation"] == "equivalent"


def test_tautology_and_contradiction():
    r = sup("s: {F: x}\ncondition: s and not s")
    for e in ALL:
        assert check_sat(r, (e,), 10)["status"] == "unsat"
    r = sup("s: {F: x}\ncondition: s or not s")
    for e in ALL:
        out = check_sat(r, (e,), 10)
        assert out["status"] == "sat" and match(r, out["witness"]) is True


def test_all_modifier():
    # contains|all [a, b] = contains a and contains b
    out = rel("s: {F|contains|all: [a, b]}\ncondition: s",
              "s1: {F|contains: a}\ns2: {F|contains: b}\ncondition: s1 and s2", ALL)
    assert out["relation"] == "equivalent"
    assert_no_disagreement(out)


def test_base64offset_semantics():
    out = rel("s: {F|base64offset|contains: 'http://'}\ncondition: s",
              "s: {F|contains: ['aHR0cDovL', 'h0dHA6Ly', 'odHRwOi8v']}\ncondition: s", ALL)
    assert out["relation"] == "equivalent"
    assert_no_disagreement(out)
