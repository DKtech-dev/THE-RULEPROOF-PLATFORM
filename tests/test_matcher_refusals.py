"""Every construct the replay matcher refuses is reported with its reason.

RuleProof reports anything it cannot decide as undetermined *with the reason*. These tests pin
each reason the independent matcher can give (matcher.refusal), and check that the reason reaches
the user: in the undetermined result of an analysis and in certificate errors.
"""
import pytest

from ruleproof import analyses, certificate, matcher
from ruleproof.sigma import compile_rule


def rule(sel, condition="sel", **extra):
    return dict({"detection": {"sel": sel, "condition": condition}}, **extra)


@pytest.mark.parametrize("doc,reason", [
    (rule({"F|contains|contains": "a"}), "repeated modifier"),
    (rule({"F|contains": None}), "modifier on null"),
    (rule({"F|exists": "yes"}), "exists takes only a boolean"),
    (rule({"F|exists|contains": True}), "exists takes only a boolean"),
    (rule({"F|gt|contains": 1}), "comparison combination"),
    (rule({"F|gt": "abc"}), "comparison combination"),
    (rule({"F|gt": int("9" * 600)}), "comparison bound exceeds decimal limits"),
    (rule({"F|contains": 5}), "string modifier on a non-string value (pySigma rejects it)"),
    (rule({"F|re|m": "a"}), "re combination"),
    (rule({"F|i|re": "a"}), "re combination"),
    (rule({"F|re": 5}), "re combination"),
    (rule({"F|cidr|contains": "10.0.0.0/8"}), "cidr combination"),
    (rule({"F|cidr": "fe80::/10"}), "IPv6"),
    (rule({"F|windash|wide": " -a"}), "encoding a windash expansion"),
    (rule({"F|base64": "a*b"}), "base64 of wildcard"),
    (rule({"F|base64offset": "a?b"}), "base64 of wildcard"),
    (rule({"F|fieldref": "G"}), "modifier fieldref"),
    (rule({"F|expand": "%x%"}), "modifier expand"),
    (rule({"F|windash|contains": " -a -b -c -d"}), "windash > 3"),
    (rule({"F": "a"}, "sel | count() > 1"), "condition"),
    (rule({"F": "a"}, 5), "condition"),
    (rule({"F": "a"}, "sel AND sel"), "condition keywords must be lower case"),
    (rule({"F": "a"}, "Not sel"), "condition keywords must be lower case"),
    (rule({"F": "a"}, "1 of se?"), "identifier wildcard"),
    (rule({"F": "a"}, "1 of (sel)"), "identifier wildcard"),
    (rule({"F": "a"}, "(sel sel"), "missing closing parenthesis"),
    (rule({"F": "a"}, "(sel"), "the condition ends early"),
    (rule({"F": "a"}, "sel and"), "the condition ends early"),
    (rule({"F": "a"}, "sel and or sel"), "unexpected operator"),
    (rule({"F": "a"}, "and sel"), "unexpected operator"),
    (rule({"F": "a"}, ") sel"), "unexpected operator"),
    (rule({"F": "a"}, "2 of sel*"), "invalid quantifier"),
    (rule({"F": "a"}, "1 of nothing*"), "invalid quantifier"),
    (rule({"F": "a"}, "other"), "unknown identifier or one outside pySigma's identifier grammar"),
    (rule({"F": "a"}, "sel sel"), "trailing tokens"),
])
def test_each_refusal_names_its_reason(doc, reason):
    assert matcher.refusal(doc) == reason
    assert matcher.evaluate(doc, {"F": "a"}) is None


@pytest.mark.parametrize("doc,reason", [
    (["detection"], "the rule is not a mapping"),
    ({"correlation": {}, "detection": {"sel": {"F": "a"}, "condition": "sel"}}, "correlation and filter rules are outside the reference semantics"),
    ({"filter": {}, "detection": {"sel": {"F": "a"}, "condition": "sel"}}, "correlation and filter rules are outside the reference semantics"),
    ({"detection": "x"}, "the detection section is not a mapping"),
    ({"detection": {"sel": {"F": "a"}, "timeframe": "5m", "condition": "sel"}}, "timeframe is outside the reference semantics"),
    ({"detection": {"bad key": {"F": "a"}, "condition": "sel"}}, "invalid search identifier 'bad key'"),
    ({"detection": {"sel": {"F": "a"}, "condition": []}}, "empty condition"),
    ({"detection": {"sel": {}, "condition": "sel"}}, "search 'sel' is empty or not a mapping or list"),
    ({"detection": {"sel": [5], "condition": "sel"}}, "keyword in 'sel' is not a string"),
    ({"detection": {"sel": {"|contains": "a"}, "condition": "sel"}}, "invalid field key '|contains'"),
    ({"detection": {"sel": {"F|Contains": "a"}, "condition": "sel"}}, "invalid field key 'F|Contains'"),
    ({"detection": {"sel": {"F|contains|all": "a"}, "condition": "sel"}}, "all modifier without a list on 'F|contains|all'"),
])
def test_rule_shape_refusals(doc, reason):
    assert matcher.refusal(doc) == reason


@pytest.mark.parametrize("doc", [
    rule({"F": "a"}),
    rule({"F|contains|all": ["a", "b"]}),
    rule({"F|re|i|s": "a.b"}),
    rule({"F|cidr": "10.0.0.0/8"}),
    rule({"F|gt": 5}),
    rule({"F|exists": True}),
    rule({"F|wide|base64offset|contains": "cmd"}),
    rule(["keyword"]),
    {"detection": {"sel1": {"F": "a"}, "_sel2": {"G": "b"}, "condition": "1 of sel* and not _sel2"}},
    {"detection": {"a": {"F": "1"}, "b": {"G": "2"}, "condition": "all of them"}},
])
def test_rules_inside_the_reference_semantics_have_no_refusal(doc):
    assert matcher.refusal(doc) is None


def test_underscore_identifiers_are_reached_only_by_underscore_patterns():
    doc = {"detection": {"sel": {"F": "a"}, "_hidden": {"G": "b"}, "condition": "all of them"}}
    assert matcher.evaluate(doc, {"F": "a"}) is True               # them skips _hidden
    doc["detection"]["condition"] = "all of _*"
    assert matcher.evaluate(doc, {"F": "a"}) is False              # _hidden does not match
    assert matcher.evaluate(doc, {"G": "b"}) is True
    doc["detection"]["condition"] = "all of THEM"
    assert matcher.evaluate(doc, {"F": "a"}) is None               # keywords are lower case


def test_quantifiers_any_and_one():
    doc = {"detection": {"s1": {"F": "a"}, "s2": {"G": "b"}, "condition": "any of s*"}}
    assert matcher.evaluate(doc, {"G": "b"}) is True
    doc["detection"]["condition"] = "1 of s*"
    assert matcher.evaluate(doc, {"H": "c"}) is False


def test_double_negation_cancels():
    doc = {"detection": {"sel": {"F": "a"}, "condition": "not not sel"}}
    assert matcher.evaluate(doc, {"F": "a"}) is True
    assert matcher.evaluate(doc, {"F": "b"}) is False


# --- the reason reaches the user ------------------------------------------------------------------
def test_an_unsupported_construct_is_reported_with_its_reason():
    # The compiler itself refuses fieldref, so this reason comes from the compiler, not the replay.
    doc = {"title": "t", "logsource": {"product": "windows"},
           "detection": {"sel": {"F|fieldref": "G"}, "condition": "sel"}}
    out = analyses.check(compile_rule(doc, "r.yml"))
    reasons = out["rule_satisfiable"].get("reasons", [])
    assert out["rule_satisfiable"]["status"] == "UNKNOWN"
    assert any("fieldref" in r for r in reasons), reasons


def test_an_undecided_witness_replay_names_the_matcher_refusal():
    # Drive _validated directly: a satisfiable result whose witness the matcher cannot decide must
    # become UNKNOWN with the matcher's own reason for the rule, and without one when it has none.
    from ruleproof.solver import SAT, Result
    sat = Result(SAT, witness={"F": "a"})
    refused = rule({"F|re|m": "a"})
    out = analyses._validated(sat, lambda w: None, None, (refused,))
    assert out.status == "UNKNOWN" and out.reasons == ["witness replay was undecided: re combination"]
    plain = analyses._validated(sat, lambda w: None, None, (rule({"F": "a"}),))
    assert plain.reasons == ["witness replay was undecided"]
    assert analyses._validated(sat, lambda w: False, None, (refused,)).reasons == ["witness replay rejected the candidate"]
    assert analyses._validated(sat, lambda w: True, None, (refused,)) is sat


@pytest.mark.parametrize("sel,reason", [
    ({1: "x"}, "invalid field key 1"),
    ({None: "x"}, "invalid field key None"),
    ({"F": []}, "empty value list on 'F'"),
    ([{}], "empty mapping in 'sel'"),
])
def test_malformed_searches_are_refused_and_never_evaluated(sel, reason):
    doc = rule(sel)
    assert matcher.refusal(doc) == reason
    assert matcher.evaluate(doc, {"F": "x"}) is None


def test_refusal_never_raises():
    reason = matcher.refusal(rule({"F|re": "a{99999999999}"}))
    assert reason.startswith("OverflowError: ")


@pytest.mark.parametrize("doc", [rule({"F": "a"}), rule({"F|contains": ["a", "b"]}), rule({"F|re|i": "a.c"}),
                                 rule({"F|cidr": "10.0.0.0/8"}), rule({"F|gt": 5}), rule(["kw"])])
def test_a_rule_without_a_refusal_is_decided_on_flat_events(doc):
    for event in ({"F": "a"}, {"F": "abc"}, {"F": "10.1.2.3"}, {"F": 7}, {"G": "kw"}, {}):
        assert matcher.evaluate(doc, event) in (True, False)


def test_certificate_errors_carry_the_refusal(tmp_path):
    path = tmp_path / "r.yml"
    path.write_text("title: t\nlogsource: {product: windows}\ndetection:\n  sel: {F: a}\n  condition: sel AND sel\n")
    with pytest.raises(certificate.CertificateError) as exc:
        certificate.certify([str(path)], "unsat")
    assert "condition outside the certificate fragment (condition keywords must be lower case)" in str(exc.value)


def test_a_refusal_after_the_condition_key_is_still_found():
    # Python keeps the rule's key order, so the condition may come before the searches it names.
    doc = {"detection": {"condition": "sel or other", "sel": {"F": "a"}, "other": {"G|re|m": "a"}}}
    assert matcher.refusal(doc) == "re combination"


def test_a_search_that_is_a_bare_string_is_refused():
    assert matcher.refusal(rule("just text")) == "search 'sel' is empty or not a mapping or list"


def test_a_keyword_does_not_hide_a_refusal_later_in_the_same_list():
    assert matcher.refusal(rule(["keyword", {"F|bogus": "a"}])) == "modifier bogus"


def test_other_errors_are_reported_with_their_type():
    reason = matcher.refusal(rule({"F|cidr": "999.1.1.1/8"}))
    assert reason.startswith("ValueError: ") and "999.1.1.1/8" in reason


def test_a_rule_value_that_is_a_mapping_is_refused_with_its_reason():
    assert matcher.refusal(rule({"F": {"nested": 1}})) == "event or rule scalar type"
