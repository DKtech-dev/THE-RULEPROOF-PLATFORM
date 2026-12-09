from itertools import combinations, product
import json
import random
import sqlite3
from copy import deepcopy

import pytest

from ruleproof import analyses, certificate, matcher, solver
from ruleproof.semantics import INDEXED_VALUES
from ruleproof.sigma import compile_rule

PROFILE = {"semantic_profile": INDEXED_VALUES}


def compile_detection(detection):
    return compile_rule({"detection": detection, "logsource": {"product": "windows"}})


def test_all_negation_and_cross_value_number_regex():
    r = compile_detection({"colors": {"F|cased|all": ["red", "blue"]},
                           "high": {"N|gt": 9007199254740992}, "low": {"N|lt": 0},
                           "pattern": {"N|re": r"\Acolor\Z"}, "blocked": {"F": "green"},
                           "condition": "colors and high and low and pattern and not blocked"})
    assert analyses.check(r)["rule_satisfiable"]["status"] == "UNSAT"
    result = analyses.check(r, PROFILE)["rule_satisfiable"]
    assert result["status"] == "SAT" and result["witness_confirmed"]
    witness = result["witness"]
    assert set(witness["F"]) == {"blue", "red"}
    assert "color" in witness["N"] and len(witness["N"]) == 3
    assert matcher.evaluate(r.doc, {**witness, "F": ["blue", "red", "GREEN"]}, **PROFILE) is False


def test_indexed_presence_vs_scalar_and_indexed_repair(tmp_path):
    present = compile_detection({"s": {"F|exists": True, "F": None}, "condition": "s"})
    assert analyses.check(present)["rule_satisfiable"]["status"] == "SAT"
    assert analyses.check(present, PROFILE)["rule_satisfiable"]["status"] == "UNSAT"
    for event in ({}, {"F": None}, {"F": []}, {"F": [None, None]}, {"F": [None, ""]}):
        assert matcher.evaluate(present.doc, event, **PROFILE) is False
    r = compile_detection({"s": {"Mark": "marker"}, "f": {"Path|contains": "/logs/"},
                           "condition": "s and not f"})
    gated = analyses.exclusions(r, PROFILE)
    assert gated["any_suppression"] == "SAT"
    assert gated["lowest_unrefuted_level"] is None
    assert gated["verdict"] == "UNDETERMINED"
    evidence = [{"Mark": "marker", "Path": ["/logs/one", "/logs/two"]},
                {"Mark": "marker", "Path": [["invalid"]]}, {"Mark": "other", "Path": "/logs/one"}]
    repaired = analyses.harden_from_evidence(r, evidence, PROFILE)
    assert repaired["accepted"] and repaired["no_lost_detections"] == "UNSAT"
    assert repaired["false_positive_impact"]["benign_events"] == 3
    assert repaired["false_positive_impact"]["benign_undecided"] == 1
    assert "--- original.yml" in repaired["patch"]
    assert matcher.evaluate(repaired["hardened_rule"], evidence[0], **PROFILE) is False


def test_backend_sqlite_json_indexed_profile_oracle():
    # Actual JSON1 execution using fixed SQL over harmless ASCII literals.
    old = compile_detection({"typed": {"F|cased|all": ["a", "b"]},
                             "blocking": {"F|cased": "x"}, "condition": "typed and not blocking"})
    new = compile_detection({"typed": {"F|cased": "a"}, "blocking": {"F|cased": "x"},
                             "condition": "typed and not blocking"})
    events = [{}, {"F": None}, {"F": []}, {"F": [None, None]}, {"F": "a"}, {"F": [None, "a", "b"]},
              {"F": ["a", "b", "x"]}, {"F": ["a", "x"]}, {"F": ["A", "b"]}, {"F": ["x", ""]}]
    with sqlite3.connect(":memory:") as connection:
        connection.execute("create table events(event text)")
        connection.executemany("insert into events values (?)", [(json.dumps(e),) for e in events])
        truth = list(connection.execute("""
            select exists(select 1 from json_each(event, '$.F') where value = 'a')
                   and exists(select 1 from json_each(event, '$.F') where value = 'b')
                   and not exists(select 1 from json_each(event, '$.F') where value = 'x'),
                   exists(select 1 from json_each(event, '$.F') where value = 'a')
                   and not exists(select 1 from json_each(event, '$.F') where value = 'x'),
                   exists(select 1 from json_each(event, '$.F') where value is not null)
            from events
        """))
    present = compile_detection({"s": {"F|exists": True}, "condition": "s"})
    assert truth == [tuple(matcher.evaluate(r.doc, ev, **PROFILE) for r in (old, new, present)) for ev in events]
    assert analyses.diff(old, new, PROFILE)["verdict"] == "BROADENED"
    assert analyses.subsumes(old, new, PROFILE).status == "UNSAT"


def test_indexed_solver_against_exhaustive_finite_partition():
    # For these exact literals, a,b,x represent every possible scalar truth class.
    values = ("a", "b", "x")
    subsets = [list(c) for i in range(4) for c in combinations(values, i)]
    events = [{"F": f, "G": g} for f, g in product(subsets, repeat=2)]
    rng = random.Random(18214)
    for _ in range(180):
        fields = {"s1": {"F|cased": "a"}, "s2": {"F|cased": "b"},
                  "s3": {"G|exists": True}, "s4": {"G": None}}
        names = [("" if rng.randrange(2) else "not ") + rng.choice(list(fields)) for _ in range(5)]
        a,b,c,d,e = names
        r = compile_detection(dict(fields, condition=[f"({a} and {b}) and ({c} or {d})", e]))
        result = analyses.check(r, PROFILE)["rule_satisfiable"]
        assert result["status"] == ("SAT" if any(matcher.evaluate(r.doc, ev, **PROFILE) for ev in events) else "UNSAT")


def test_certificate_rejects_corruption_and_changed_scope(tmp_path, monkeypatch):
    a = tmp_path / "a.yml"
    b = tmp_path / "b.yml"
    a.write_text("detection: {s: {Color: 'blue'}, condition: s}\n")
    b.write_text("detection: {s: {Color: ['BLUE', 'green']}, condition: s}\n")
    proof = certificate.certify([a, b], "subsumes")
    monkeypatch.setattr(solver, "solve", lambda *_: pytest.fail("verification ran the production solver"))
    assert certificate.verify(proof, [a, b])["claim"] == "subsumes"
    for invalid in (dict(proof, proof=0), dict(proof, semantic_profile=INDEXED_VALUES),
                    dict(proof, unicode_version="0"), dict(proof, claim="equivalent")):
        with pytest.raises(certificate.CertificateError):
            certificate.verify(invalid, [a, b])
    invalid = deepcopy(proof)
    invalid["proof"][1].pop()
    with pytest.raises(certificate.CertificateError, match="cover"):
        certificate.verify(invalid, [a, b])
    a.write_text(a.read_text() + "# changed")
    with pytest.raises(certificate.CertificateError, match="digest"):
        certificate.verify(proof, [a, b])


@pytest.mark.parametrize("fragment", [
    "s: {Color: ['blue', 'green']}", "s: {Color: 'b*'}", "s: [[{Color: blue}]]",
])
def test_certificate_abstains_on_counterexample_or_unsupported_input(tmp_path, fragment):
    rule_path = tmp_path / "rule.yml"
    rule_path.write_text(f"detection:\n  {fragment}\n  condition: s\n")
    with pytest.raises(certificate.CertificateError):
        certificate.certify([rule_path], "unsat")


def test_certificate_preserves_missing_and_null_distinction(tmp_path):
    rule_path = tmp_path / "rule.yml"
    rule_path.write_text("detection: {s: {F|exists: true, F: null}, condition: s}\n")
    with pytest.raises(certificate.CertificateError, match="counterexample"):
        certificate.certify([rule_path], "unsat")
    rule_path.write_text("detection: {s: {F|cased|all: ['red', 'blue']}, condition: s}\n")
    assert certificate.verify(certificate.certify([rule_path], "unsat"), [rule_path])["claim"] == "unsat"


def test_indexed_certificate_uses_all_subsets_and_binds_profile(tmp_path):
    old = tmp_path / "old.yml"
    new = tmp_path / "new.yml"
    old.write_text("detection: {s: {F|cased|all: ['a', 'b']}, condition: s}\n")
    new.write_text("detection: {s: {F|cased: 'a'}, condition: s}\n")
    with pytest.raises(certificate.CertificateError, match="counterexample"):
        certificate.certify([old], "unsat", **PROFILE)
    cert = certificate.certify([old, new], "subsumes", **PROFILE)
    assert len(cert["proof"][1]) == 8
    assert certificate.verify(cert, [old, new], claim="subsumes", **PROFILE)["semantic_profile"] == INDEXED_VALUES
    with pytest.raises(certificate.CertificateError, match="profile"):
        certificate.verify(cert, [old, new])
