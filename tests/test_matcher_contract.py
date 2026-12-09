"""Behaviour of the replay matcher, pinned modifier by modifier (second mutation-testing round).

Every witness RuleProof reports is replayed through ruleproof.matcher, so each corner below is a
case where a surviving mutant changed a verdict and no test noticed. Expected values are derived
independently: encodings with Python's codecs and base64 module, never with the matcher itself.
"""
import base64

import pytest

from ruleproof import matcher
from ruleproof.semantics import INDEXED_VALUES


def ev(item, event, condition="sel", **kw):
    return matcher.evaluate({"detection": {"sel": item, "condition": condition}}, event, **kw)


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


# --- regular expressions and their flags ------------------------------------------------------
def test_regex_flags_change_matching_and_only_known_flags_are_accepted():
    assert ev({"F|re": "abc"}, {"F": "xABCx"}) is False
    assert ev({"F|re|i": "abc"}, {"F": "xABCx"}) is True
    assert ev({"F|re|ignorecase": "abc"}, {"F": "xABCx"}) is True
    assert ev({"F|re": "a.b"}, {"F": "a\nb"}) is False
    assert ev({"F|re|s": "a.b"}, {"F": "a\nb"}) is True
    assert ev({"F|re|dotall": "a.b"}, {"F": "a\nb"}) is True
    assert ev({"F|re|i|s": "a.b"}, {"F": "A\nB"}) is True            # both flags together
    assert ev({"F|re|i": "a.b"}, {"F": "a\nb"}) is False              # i alone does not imply s
    assert ev({"F|re|s": "abc"}, {"F": "ABC"}) is False               # s alone does not imply i
    assert ev({"F|re|i|ignorecase": "a"}, {"F": "a"}) is None         # the same flag twice
    assert ev({"F|re|m": "a"}, {"F": "a"}) is None                    # unknown flag
    assert ev({"F|re": 5}, {"F": "5"}) is None                        # regex must be a string


# --- modifier chains ------------------------------------------------------------------------
def test_all_requires_a_list_and_every_value():
    assert ev({"F|contains|all": ["a", "b"]}, {"F": "xaybx"}) is True
    assert ev({"F|contains|all": ["a", "b"]}, {"F": "xax"}) is False
    assert ev({"F|contains|all": "a"}, {"F": "a"}) is None
    assert ev({"F|cidr|all": ["10.0.0.0/8", "10.1.0.0/16"]}, {"F": "10.1.2.3"}) is True
    assert ev({"F|cidr|all": ["10.0.0.0/8", "10.1.0.0/16"]}, {"F": "10.2.0.1"}) is False


def test_cased_does_not_stop_the_modifiers_after_it():
    assert ev({"F|cased|contains": "abc"}, {"F": "xabcx"}) is True
    assert ev({"F|cased|contains": "abc"}, {"F": "xABCx"}) is False
    assert ev({"F|all|contains": ["abc"]}, {"F": "xabcx"}) is True


def test_exists_takes_only_a_boolean_and_no_other_modifier():
    assert ev({"F|exists": True}, {"F": "x"}) is True
    assert ev({"F|exists": False}, {"G": "x"}) is True
    assert ev({"F|exists": "yes"}, {"F": "x"}) is None
    assert ev({"F|exists|contains": True}, {"F": "x"}) is None


def test_cidr_accepts_host_bits_and_refuses_ipv6():
    assert ev({"F|cidr": "10.0.0.1/8"}, {"F": "10.200.0.1"}) is True     # host bits set in the network
    assert ev({"F|cidr": "10.0.0.1/8"}, {"F": "11.0.0.1"}) is False
    assert ev({"F|cidr": "fe80::/10"}, {"F": "fe80::1"}) is None
    assert ev({"F|cidr": 10}, {"F": "10.0.0.1"}) is None


def test_comparison_bounds_have_size_limits_at_512_digits_and_exponent_1000():
    assert ev({"N|gt": int("9" * 512)}, {"N": "1"}) is False
    assert ev({"N|gt": int("9" * 513)}, {"N": "1"}) is None
    assert ev({"N|lt": float("1e300")}, {"N": "1"}) is True
    import decimal
    assert ev({"N|gt": decimal.Decimal("1E+1000")}, {"N": "1"}) is False
    assert ev({"N|gt": decimal.Decimal("1E+1001")}, {"N": "1"}) is None
    assert ev({"N|gt": decimal.Decimal("1E-1000")}, {"N": "1"}) is True
    assert ev({"N|gt": decimal.Decimal("1E-1001")}, {"N": "1"}) is None


def test_numbers_trim_only_whitespace():
    assert ev({"N|gt": 3}, {"N": " 5 "}) is True
    assert ev({"N|gt": 3}, {"N": "X5X"}) is False


def test_booleans_are_compared_as_lower_case_text():
    assert ev({"F": "true"}, {"F": True}) is True
    assert ev({"F|cased": "true"}, {"F": True}) is True
    assert ev({"F|cased": "TRUE"}, {"F": True}) is False
    assert ev({"F|cased": "false"}, {"F": False}) is True
    assert ev({"F|cased": "FALSE"}, {"F": False}) is False
    assert ev({"F": True}, {"F": "true"}) is True
    assert ev({"F": False}, {"F": "true"}) is False


def test_pattern_cache_keeps_equal_values_of_different_types_apart():
    matcher._cached_patterns.cache_clear()
    assert ev({"F": 1}, {"F": "1"}) is True                  # caches the pattern for the integer 1
    assert ev({"F": True}, {"F": "true"}) is True            # True == 1, yet its text is "true"
    assert ev({"F": True}, {"F": "1"}) is False


# --- encodings, derived with Python's codecs ---------------------------------------------------
@pytest.mark.parametrize("mod,raw", [
    ("wide", "ping".encode("utf-16-le")),
    ("utf16le", "ping".encode("utf-16-le")),
    ("utf16be", "ping".encode("utf-16-be")),
    ("utf16", b"\xff\xfe" + "ping".encode("utf-16-le")),
])
def test_utf16_encodings_then_base64(mod, raw):
    assert ev({f"F|{mod}|base64": "ping"}, {"F": b64(raw)}) is True
    assert ev({f"F|{mod}|base64|contains": "ping"}, {"F": "x " + b64(raw) + " y"}) is True
    wrong = "pinq".encode("utf-16-be" if mod == "utf16be" else "utf-16-le")
    assert ev({f"F|{mod}|base64": "ping"}, {"F": b64(wrong)}) is False


def test_utf16_variants_are_different_encodings():
    le, be = b64("ab".encode("utf-16-le")), b64("ab".encode("utf-16-be"))
    assert ev({"F|utf16le|base64": "ab"}, {"F": be}) is False
    assert ev({"F|utf16be|base64": "ab"}, {"F": le}) is False
    assert ev({"F|utf16|base64": "ab"}, {"F": le}) is False                  # utf16 carries a byte order mark


def test_plain_base64():
    assert ev({"F|base64": "hello"}, {"F": b64(b"hello")}) is True
    assert ev({"F|base64": "hello"}, {"F": b64(b"hellp")}) is False
    assert ev({"F|base64|contains": "a*b"}, {"F": "x"}) is None                # base64 of a wildcard


@pytest.mark.parametrize("prefix", [b"", b"x", b"xy", b"xyz", b"wxyz"])
@pytest.mark.parametrize("suffix", [b"", b"!", b"!?", b"!?#"])
def test_base64offset_finds_the_needle_at_every_alignment(prefix, suffix):
    encoded = b64(prefix + b"ping" + suffix)
    assert ev({"F|base64offset|contains": "ping"}, {"F": encoded}) is True


@pytest.mark.parametrize("prefix", [b"", b"x", b"xy"])
def test_base64offset_rejects_a_change_in_a_fully_determined_character(prefix):
    # base64offset keeps only the base64 characters fully determined by the needle (as pySigma
    # does), so a change confined to the low bits of the last byte can still match; a change in
    # the first or a middle byte cannot.
    for other in (b"oing", b"qing", b"pong", b"pxng", b"piog"):
        assert ev({"F|base64offset|contains": "ping"}, {"F": b64(prefix + other + b"!!!")}) is False


def test_base64offset_of_utf16():
    raw = b"\x00" + "cmd".encode("utf-16-le")
    assert ev({"F|wide|base64offset|contains": "cmd"}, {"F": b64(raw)}) is True


# --- windash with other modifiers --------------------------------------------------------------
def test_windash_followed_by_an_encoding_is_undecided_only_when_it_expands():
    assert ev({"F|windash|wide|base64|contains": " -e"}, {"F": "x"}) is None
    no_dash = b64("abc".encode("utf-16-le"))
    assert ev({"F|windash|wide|base64": "abc"}, {"F": no_dash}) is True


def test_windash_alternatives_replace_each_dash_independently():
    assert ev({"F|windash": "-a /b"}, {"F": "/a -b"}) is True
    assert ev({"F|windash": "-a /b"}, {"F": "—a –b"}) is True


# --- searches and conditions -------------------------------------------------------------------
def test_empty_selections_are_undecided():
    assert ev({}, {"F": "x"}) is None
    assert ev([], {"F": "x"}) is None


def test_empty_field_name_and_odd_modifier_spelling_are_undecided():
    assert ev({"|contains": "x"}, {"": "x"}) is None
    assert ev({"F|Contains": "x"}, {"F": "x"}) is None


def test_keyword_search_skips_null_fields():
    assert ev(["abc"], {"A": None, "B": "xyz"}) is False
    assert ev(["abc"], {"A": None, "B": "xabcx"}) is True


def test_condition_keywords_must_be_lower_case():
    doc = {"detection": {"a": {"F": "1"}, "b": {"G": "2"}, "condition": "a AND b"}}
    assert matcher.evaluate(doc, {"F": "1", "G": "2"}) is None
    doc["detection"]["condition"] = "a and b"
    assert matcher.evaluate(doc, {"F": "1", "G": "2"}) is True


def test_condition_with_a_pipe_is_undecided():
    doc = {"detection": {"a": {"F": "1"}, "condition": "a | count() > 1"}}
    assert matcher.evaluate(doc, {"F": "1"}) is None


def test_all_of_counts_every_hit_and_them_excludes_the_condition():
    doc = {"detection": {"sel1": {"F": "1"}, "sel2": {"G": "2"}, "condition": "all of sel*"}}
    assert matcher.evaluate(doc, {"F": "1", "G": "2"}) is True
    assert matcher.evaluate(doc, {"F": "1", "G": "3"}) is False
    doc["detection"]["condition"] = "all of them"
    assert matcher.evaluate(doc, {"F": "1", "G": "2"}) is True


def test_identifier_patterns_allow_capitals_but_not_other_wildcards():
    doc = {"detection": {"selX1": {"F": "1"}, "condition": "1 of selX*"}}
    assert matcher.evaluate(doc, {"F": "1"}) is True
    doc["detection"]["condition"] = "1 of selX?"
    assert matcher.evaluate(doc, {"F": "1"}) is None


@pytest.mark.parametrize("doc", [
    {"correlation": {"type": "event_count"}, "detection": {"a": {"F": "1"}, "condition": "a"}},
    {"filter": {"rules": []}, "detection": {"a": {"F": "1"}, "condition": "a"}},
    {"detection": {"a": {"F": "1"}, "timeframe": "5m", "condition": "a"}},
    {"detection": {"a b": {"F": "1"}, "condition": "a"}},
    {"detection": {"a|x": {"F": "1"}, "condition": "a"}},
    {"detection": {"a": {"F": "1"}, "condition": []}},
])
def test_rule_shapes_outside_the_reference_semantics_are_undecided(doc):
    assert matcher.evaluate(doc, {"F": "1"}) is None


def test_malformed_inputs_are_undecided():
    rule = {"detection": {"a": {"F": "1"}, "condition": "a"}}
    assert matcher.evaluate(rule, ["F"]) is None
    assert matcher.evaluate(rule, {1: "1", "F": "1"}) is None
    assert matcher.evaluate(["detection"], {"F": "1"}) is None


# --- indexed values ----------------------------------------------------------------------------
def test_indexed_values_presence_and_lists_of_selections():
    p = {"semantic_profile": INDEXED_VALUES}
    assert ev({"F|exists": False}, {"F": []}, **p) is True
    assert ev({"F|exists": True}, {"F": []}, **p) is False
    assert ev({"F|exists": True}, {"F": ["x"]}, **p) is True
    assert ev([{"F|contains": "b"}], {"F": ["a", "xbx"]}, **p) is True
    assert ev([{"F|contains": "b"}], {"F": ["a", "xbx"]}) is None          # scalar profile: lists are undecided


def test_safe_search_is_false_when_indexed_values_are_not_flat():
    assert matcher._safe_search({"F": [{"a": 1}]}, ["abc"], semantic_profile=INDEXED_VALUES) is False


# --- third round: exact compile flags, modifier order, and the byte-order mark ---------------------
@pytest.mark.parametrize("mods,flags", [
    (("re",), 0), (("re", "i"), "I"), (("re", "s"), "S"), (("re", "i", "s"), "IS"),
])
def test_regex_is_compiled_with_exactly_the_requested_flags(mods, flags):
    # ASCII semantics plus only the flags the rule asks for; any extra flag bit is a different regex
    # dialect from the one pySigma backends deploy.
    import re
    want = re.ASCII
    for f in flags or "":
        want |= getattr(re, f)
    (kind, rx), = matcher._value_patterns(mods, "a.b")
    assert kind == "re" and rx.flags == want


def test_wide_after_contains_encodes_around_the_wildcards():
    # pySigma applies modifiers in order: contains adds the wildcards, wide then encodes only the
    # literal characters and keeps the wildcards.
    wide = "cmd".encode("utf-16le").decode("utf-8")
    assert ev({"F|contains|wide": "cmd"}, {"F": "xx" + wide + "yy"}) is True
    assert ev({"F|contains|wide": "cmd"}, {"F": "xx" + "cmx".encode("utf-16le").decode("utf-8") + "yy"}) is False
    assert ev({"F|contains|wide": "cmd"}, {"F": "xxcmdyy"}) is False


def test_base64_of_text_that_starts_with_a_byte_order_mark_character_stays_utf8():
    # Only the utf16 modifier writes a little-endian byte-order mark. A rule value that merely begins
    # with U+FEFF is UTF-8 text, so its base64 starts with the bytes EF BB BF.
    value = "﻿cmd"
    assert ev({"F|base64": value}, {"F": b64(value.encode("utf-8"))}) is True
    assert ev({"F|base64": value}, {"F": b64(b"\xff\xfe" + b"cmd")}) is False


# --- fourth round: exact base64offset fragments, identifier spelling, refused search keys ------------
def pysigma_base64offset(value: str):
    # pySigma's construction (sigma/modifiers.py): encode at the three byte offsets after padding with
    # spaces, then drop the characters the padding or the following bytes influence.
    out = []
    for i in range(3):
        enc = b64((" " * i + value).encode("utf-8"))
        start, end = (0, 2, 3)[i], (0, 3, 2)[(len(value) + i) % 3]
        out.append(enc[start:len(enc) - end])
    return out


@pytest.mark.parametrize("value", ["a", "ab", "ping", "/bin/bash", "abcdefg", "powershell -enc", "x" * 13])
def test_base64offset_fragments_equal_pysigmas_exactly(value):
    pats = matcher._value_patterns(("base64offset",), value)
    got = ["".join(t for t in p[1]) for p in pats]
    # matching is case-insensitive unless the rule says |cased, so the fragments are compared folded
    assert got == [f.lower() for f in pysigma_base64offset(value)]


def test_identifiers_may_use_capital_letters():
    doc = {"detection": {"Selection": {"F": "a"}, "condition": "Selection"}}
    assert matcher.evaluate(doc, {"F": "a"}) is True
    assert matcher.evaluate(doc, {"F": "b"}) is False


def test_a_search_key_that_is_not_an_identifier_makes_the_rule_undecided():
    doc = {"detection": {"sel": {"F": "a"}, "bad key": {"F": "b"}, "condition": "sel"}}
    assert matcher.evaluate(doc, {"F": "a"}) is None
