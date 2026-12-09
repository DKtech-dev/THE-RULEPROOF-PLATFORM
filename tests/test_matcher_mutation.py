"""Matcher tests added from mutation testing (mutmut 3.9 on src/ruleproof/matcher.py).

Each test pins a behaviour that a surviving mutant changed without any test noticing. The
matcher is the replay oracle for every witness, so its corner cases matter more than most.
"""
import pytest

from ruleproof import matcher

LS = {"product": "windows"}


def ev(item, event):
    return matcher.evaluate({"logsource": LS, "detection": {"sel": item, "condition": "sel"}}, event)


# --- case folding -------------------------------------------------------------------------
def test_fold_keeps_length_when_casefold_and_lower_both_expand():
    # U+0130 (I with dot above): casefold and lower are both two characters; the matcher
    # keeps the character itself so folding stays length preserving.
    assert matcher._fold("\u0130") == "\u0130"
    assert matcher._fold("a\u0130b") == "a\u0130b"
    assert ev({"F": "\u0130"}, {"F": "\u0130"}) is True
    assert ev({"F": "i\u0307"}, {"F": "\u0130"}) is False


def test_fold_of_non_ascii_text_is_per_character():
    assert matcher._fold("\u00c4RGER") == "\u00e4rger"
    assert ev({"F": "\u00e4rger"}, {"F": "\u00c4RGER"}) is True
    assert ev({"F": "\u00e4r?er"}, {"F": "\u00c4RGER"}) is True        # ? is one character
    assert ev({"F|contains": "\u00df"}, {"F": "STRA\u1e9eE"}) is True   # capital sharp s folds to \u00df
    assert ev({"F": "\u03bc"}, {"F": "\u00b5"}) is True                  # micro sign folds to mu


# --- numbers --------------------------------------------------------------------------------
def test_only_ascii_whitespace_is_trimmed_around_numbers():
    assert matcher._decimal(" 5\t") == 5
    assert matcher._decimal("\u00a05") is None        # NO-BREAK SPACE is not trimmed
    assert matcher._decimal("5\u2003") is None
    assert ev({"N|gt": 4}, {"N": "\u00a05"}) is False


# --- wildcard escapes -------------------------------------------------------------------------
def test_backslash_escapes_only_star_question_and_backslash():
    tok = matcher._tokens_of
    assert tok("a\\*b") == ["a", "*", "b"]
    assert tok("a\\?b") == ["a", "?", "b"]
    assert tok("a\\\\b") == ["a", "\\", "b"]
    assert tok("a\\Xb") == ["a", "\\", "X", "b"]
    assert tok("a\\") == ["a", "\\"]
    # In C:\X\* the backslash before X is literal and \* is a literal star.
    assert ev({"F": "C:\\X\\*"}, {"F": "c:\\x*"}) is True
    assert ev({"F": "C:\\X\\*"}, {"F": "c:\\x\\*"}) is False
    assert ev({"F": "C:\\X\\*"}, {"F": "c:\\xy"}) is False


# --- windash ----------------------------------------------------------------------------------
@pytest.mark.parametrize("dash", ["-", "/", "\u2013", "\u2014", "\u2015"])
def test_windash_alternatives_after_a_space(dash):
    assert ev({"CommandLine|windash|contains": " -enc"}, {"CommandLine": f"ps {dash}enc x"}) is True
    assert ev({"CommandLine|windash|contains": "x -enc"}, {"CommandLine": f"x {dash}enc"}) is True


def test_windash_dash_inside_a_word_is_not_replaced():
    assert ev({"F|windash": "a-b"}, {"F": "a/b"}) is False


def test_windash_limit_is_three_dash_positions():
    three = " -a -b -c"
    assert ev({"F|windash|contains": three}, {"F": " /a \u2013b \u2015c"}) is True
    with pytest.raises(matcher.Undecided):
        matcher._windash_tokens(matcher._tokens_of(three + " -d"))
    assert ev({"F|windash|contains": three + " -d"}, {"F": three + " -d"}) is None


# --- semantic profile reaches every entry point --------------------------------------------
PROFILE_DOC = {"logsource": LS, "detection": {"sel": {"F": "a"}, "kw": ["abc"], "condition": "sel or kw"}}


def test_every_entry_point_honours_the_semantic_profile():
    from ruleproof.semantics import INDEXED_VALUES, SCALAR
    listed = {"F": ["x", "a"]}
    for profile, want in ((SCALAR, None), (INDEXED_VALUES, True)):
        assert matcher.evaluate(PROFILE_DOC, listed, semantic_profile=profile) is want
        assert matcher.evaluate_search(PROFILE_DOC, "sel", listed, semantic_profile=profile) is want
        assert matcher.evaluate_search(PROFILE_DOC, "kw", {"G": ["zz", "xabcx"]}, semantic_profile=profile) is want
        assert matcher.evaluate_guard(PROFILE_DOC, ("id", "sel"), listed, semantic_profile=profile) is want
        assert matcher._safe_search(listed, {"F": "a"}, semantic_profile=profile) is (want is True)


def test_nested_mixed_polarity_exclusion_is_undecided_in_shadow_mode():
    doc = {"detection": {"a": {"F": "1"}, "b": {"G": "2"}, "condition": "a and not (a and not b)"}}
    assert matcher.evaluate(doc, {"F": "1", "G": "3"}, shadow=True) is None
    flat = {"detection": {"a": {"F": "1"}, "b": {"G": "2"}, "condition": "a and not b"}}
    assert matcher.evaluate(flat, {"F": "1", "G": "2"}, shadow=True) is True
    assert matcher._has_negation(("and", [("id", "a"), ("not", ("id", "b"))])) is True
    assert matcher._has_negation(("or", [("id", "a"), ("id", "b")])) is False


def test_safe_search_reports_false_when_the_search_cannot_be_evaluated():
    assert matcher._safe_search({"F": "x"}, {"F|re": "("}) is False
    assert matcher._safe_search({"F": ["x"]}, {"F": "x"}) is False


def test_explicit_null_in_scalar_events():
    null_rule = {"detection": {"sel": {"F": None}, "condition": "sel"}}
    text_rule = {"detection": {"sel": {"F": "x"}, "condition": "sel"}}
    assert matcher.evaluate(null_rule, {"F": None}) is True
    assert matcher.evaluate(text_rule, {"F": None}) is False
    assert matcher.evaluate({"detection": {"sel": {"F|exists": True}, "condition": "sel"}}, {"F": None}) is True
