"""Logsource `definition` is documentation, not scope (Sigma specification; pySigma matches
log sources on category, product and service only)."""
import json

from ruleproof import analyses as A, certificate as CERT
from ruleproof.overlap import overlap
from ruleproof.sigma import compile_rule, logsource_scope

BASE = {"title": "t", "logsource": {"product": "windows", "category": "process_creation"},
        "detection": {"sel": {"Image|endswith": "\\cmd.exe"}, "condition": "sel"}}


def _rule(**logsource):
    doc = json.loads(json.dumps(BASE))
    doc["logsource"].update(logsource)
    return compile_rule(doc, "r.yml")


def test_scope_ignores_only_definition():
    assert logsource_scope({"product": "w", "definition": "x"}) == {"product": "w"}
    assert logsource_scope({"product": "w", "description": "x"}) == {"product": "w", "description": "x"}


def test_diff_definition_only_change_is_decided():
    out = A.diff(_rule(), _rule(definition="Requirements: Sysmon with process creation"))
    assert out["verdict"] == "EQUIVALENT"
    assert out["logsource_changed"] is False


def test_diff_semantic_logsource_change_stays_undetermined():
    for change in ({"category": "image_load"}, {"product": "Windows"}, {"service": "sysmon"}):
        out = A.diff(_rule(), _rule(**change))
        assert out["verdict"] == "UNDETERMINED", change
        assert out["logsource_changed"] is True


def test_overlap_scope_ignores_definition():
    a, b = _rule(), _rule(definition="any text")
    result = overlap([a, b], {})
    kinds = {f["kind"] for f in result["findings"]}
    assert "duplicate" in kinds


def test_certificate_accepts_definition_only_change(tmp_path):
    import yaml
    p1, p2 = tmp_path / "a.yml", tmp_path / "b.yml"
    p1.write_text(yaml.safe_dump(BASE))
    doc = json.loads(json.dumps(BASE))
    doc["logsource"]["definition"] = "documentation only"
    p2.write_text(yaml.safe_dump(doc))
    proof = CERT.certify([str(p1), str(p2)], "equivalent")
    CERT.verify(json.loads(CERT.serialize(proof)), [str(p1), str(p2)], claim="equivalent")
    doc["logsource"]["category"] = "image_load"
    p2.write_text(yaml.safe_dump(doc))
    try:
        CERT.certify([str(p1), str(p2)], "equivalent")
    except CERT.CertificateError as exc:
        assert "logsource" in str(exc)
    else:
        raise AssertionError("a certificate across different scopes must be refused")


def test_z3_harness_reports_keywords_as_not_encodable():
    import pytest
    import z3_oracle
    rule = compile_rule({"title": "k", "logsource": {"product": "x"},
                         "detection": {"kw": ["evil"], "condition": "kw"}}, "k.yml")
    with pytest.raises(NotImplementedError):
        z3_oracle.z3_status(rule.formula)


def test_z3_harness_uses_documented_fold():
    import z3_oracle
    from ruleproof.logic import And, Not
    kelvin = compile_rule({"title": "k", "logsource": {"product": "x"},
                           "detection": {"s": {"F": "K"}, "condition": "s"}}, "k.yml")
    plain = compile_rule({"title": "k", "logsource": {"product": "x"},
                          "detection": {"s": {"F": "k"}, "condition": "s"}}, "k.yml")
    # Kelvin sign folds to 'k': the two rules are equivalent under the documented fold.
    assert z3_oracle.z3_status(And(kelvin.formula, Not(plain.formula))) == "UNSAT"
    assert z3_oracle.z3_status(And(plain.formula, Not(kelvin.formula))) == "UNSAT"


def test_regex_flag_long_spellings_match_pysigma():
    def rule(mods):
        return compile_rule({"title": "r", "logsource": {"product": "x"},
                             "detection": {"s": {f"F|re|{mods}": "^ab.c$"}, "condition": "s"}}, "r.yml")
    short, long_ = rule("i|s"), rule("ignorecase|dotall")
    assert A.diff(short, long_)["verdict"] == "EQUIVALENT"
    assert A.diff(rule("i"), rule("ignorecase|i"))["verdict"] == "UNDETERMINED"   # repeated flag
    assert A.diff(rule("i"), rule("multiline"))["verdict"] == "UNDETERMINED"      # m not modelled


def test_custom_logsource_attribute_may_hold_a_list():
    # SigmaHQ rpc_firewall rules carry `references:` (a list) inside logsource; pySigma accepts it.
    a = _rule(references=["https://example.org/a"])
    b = _rule(references=["https://example.org/a"])
    assert a.ok and b.ok
    assert a.scope == b.scope
    assert not _rule(references=["https://example.org/b"]).scope == a.scope  # still compared


def test_matching_logsource_keys_must_be_strings():
    assert _rule(product=["windows"]).error == "condition: invalid logsource"
    assert _rule(service=None).error == "condition: invalid logsource"
