import pytest

from sigmaoracle import wildcard as W
from sigmaoracle.matcher import match, wildcard_match
from sigmaoracle.rule import _string_alternatives
from helpers import rule, sup


def alts(v, mods):
    return [W.render(p) for p in _string_alternatives("F", v, mods)]


def test_escapes():
    assert W.parse(r"a\*b") == (("lit", "a"), ("lit", "*"), ("lit", "b"))
    assert W.parse(r"a\\*") == (("lit", "a"), ("lit", "\\"), ("star",))
    assert W.parse(r"C:\Windows\x") == tuple(("lit", c) for c in "C:\\Windows\\x")
    assert W.parse("a\\") == (("lit", "a"), ("lit", "\\"))
    assert W.parse(r"\?") == (("lit", "?"),)
    assert W.parse(r"\\\\") == (("lit", "\\"), ("lit", "\\"))


def test_base64offset_known_values():
    # Sigma modifier appendix example and a SigmaHQ rule's hand-written UTF-16 fragments
    assert alts("http://", ["base64offset", "contains"]) == ["*aHR0cDovL*", "*h0dHA6Ly*", "*odHRwOi8v*"]
    assert alts("::FromBase64String", ["wide", "base64offset", "contains"]) == [
        "*OgA6AEYAcgBvAG0AQgBhAHMAZQA2ADQAUwB0AHIAaQBuAGcA*",
        "*oAOgBGAHIAbwBtAEIAYQBzAGUANgA0AFMAdAByAGkAbgBnA*",
        "*6ADoARgByAG8AbQBCAGEAcwBlADYANABTAHQAcgBpAG4AZw*"]
    assert alts("cmd", ["base64"]) == ["Y21k"]
    assert alts("cmd", ["utf16be"]) == ["\x00c\x00m\x00d"]


def test_windash_positions():
    p, n = W.windash(W.parse(" -c /d a-b --x"))
    assert n == 3  # ' -c', ' /d', '-x' in '--x'; 'a-b' is not at a word start
    r = sup("""
    s:
      F|windash|contains: ' -c '
    condition: s
    """)
    for d in ["-", "/", "\u2013", "\u2014", "\u2015"]:
        assert match(r, {"F": f"x {d}c y"}) is True
    assert match(r, {"F": "x _c y"}) is False


def test_casefold_semantics():
    p = W.parse("k")
    assert wildcard_match(p, "K", False) and wildcard_match(p, "\u212a", False)  # Kelvin sign
    assert not wildcard_match(p, "\u212a", True)
    assert not wildcard_match(W.parse("ss"), "\u00df", False)  # length preserving
    assert wildcard_match(W.parse("\u00df"), "\u1e9e", False)  # capital sharp s folds to ß? (lower)


@pytest.mark.parametrize("det", [
    "s: {F|contains|startswith: x}\ncondition: s",
    "s: {F|re|m: x}\ncondition: s",
    "s: {F|i: x}\ncondition: s",
    "s: {F|fieldref: G}\ncondition: s",
    "s: {F|Contains: x}\ncondition: s",
    "s: {F|utf16|base64: x}\ncondition: s",
    "s: {F|contains|base64: x}\ncondition: s",
    "s: {F|cidr: '::1/128'}\ncondition: s",
    "s: {F|cidr: 10.0.0.1/8}\ncondition: s",
    "s: {F|gt: abc}\ncondition: s",
    "s: {F|all: x}\ncondition: s",
    "s: {F: [x, null]}\ncondition: s",
    "s: {F: 010}\ncondition: s",
    "s: {F: 1.50}\ncondition: s",
    "s: {F|exists: yes}\ncondition: s",
    "s: {'|contains': x}\ncondition: s",
    "s: {F|re: '\\bx'}\ncondition: s",
    "s: {F|re: '(?i)x'}\ncondition: s",
    "s: {F|contains: 5}\ncondition: s",
    "s: {F: {G: x}}\ncondition: s",
    "s: []\ncondition: s",
    "s: x\ncondition: s",
])
def test_unsupported_items(det):
    assert not rule(det).supported


def test_integers_and_booleans_as_text():
    r = sup("s: {EventID: 4688, Flag: true}\ncondition: s")
    assert match(r, {"EventID": "4688", "Flag": "TRUE"}) is True
    assert match(r, {"EventID": "04688", "Flag": "true"}) is False


def test_decimal_bound_spelling_ok_in_comparison():
    r = sup("s: {F|gt: 1.50}\ncondition: s")
    assert match(r, {"F": "1.6"}) is True and match(r, {"F": "1.5"}) is False
    assert match(r, {"F": "+2"}) is None and match(r, {"F": "abc"}) is False
