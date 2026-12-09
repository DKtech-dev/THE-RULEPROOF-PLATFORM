"""Regression fixtures for the external assessment's issues A and B: each reproduces a false
certificate or a widening repair of the old ARC prototype and asserts RuleProof's behaviour."""
from ruleproof.sigma import compile_rule
from ruleproof import analyses as A, matcher
from ruleproof.solver import solve, SAT, UNSAT, UNKNOWN
from ruleproof.logic import And, Not


def rule(det, cat="process_creation"):
    return compile_rule({"title": "t", "id": "x", "logsource": {"product": "windows", "category": cat},
                         "detection": det})


def test_A1_unsupported_hitset_is_never_certified():
    # ARC skipped the only hit-set (an unsupported operator) and printed ROBUST.
    r = rule({"selection": {"CommandLine|expand": "%evil%"},
              "filter": {"Image|endswith": "\\notepad.exe"},
              "condition": "selection and not filter"})
    e = A.exclusions(r)
    assert e["verdict"] not in ("INERT_EXCLUSIONS", "RESISTS_UNPRIV", "RESISTS_PRIV")
    assert all(b["suppresses_hits"]["status"] != UNSAT for b in e["branches"])


def test_A2_list_of_maps_exclusion_is_analysed():
    r = rule({"selection": {"Image|endswith": "\\cmd.exe"},
              "filter_list": [{"CommandLine|contains": "benign"}, {"User": "svc"}],
              "condition": "selection and not 1 of filter_*"})
    e = A.exclusions(r)
    b = e["branches"][0]
    assert b["suppresses_hits"]["status"] == SAT and b["suppresses_hits"]["witness_confirmed"]
    w = b["suppresses_hits"]["witness"]
    assert matcher.evaluate(r.doc, w) is False and matcher.evaluate(r.doc, w, shadow=True) is True


def test_A3_wildcards_are_wildcards():
    # 'C:\Temp\\*' is the prefix C:\Temp\ followed by a wildcard; ARC read it literally.
    r = rule({"selection": {"Image|endswith": "\\evil.exe"},
              "filter": {"Image": "C:\\Temp\\\\*"},
              "condition": "selection and not filter"})
    b = A.exclusions(r)["branches"][0]
    assert b["suppresses_hits"]["status"] == SAT
    assert b["suppresses_hits"]["witness"]["Image"].lower().startswith("c:\\temp\\")
    # while 'C:\Temp\*' is a literal star: a real Image can still match it, exactly once
    r2 = rule({"selection": {"Image|endswith": "\\evil.exe"}, "filter": {"Image": "C:\\Temp\\*"},
               "condition": "selection and not filter"})
    assert A.exclusions(r2)["branches"][0]["suppresses_hits"]["status"] == UNSAT


def test_B_repair_keeps_modifiers_and_never_widens():
    # cased must survive the rewrite; contains|all must never become an OR list
    r = rule({"selection": {"Image|endswith": "\\rundll32.exe"},
              "filter": {"Image|endswith|cased": "C:\\Windows\\App\\rundll32.exe",
                         "TargetFilename|contains|all": ["C:\\ProgramData\\Vendor\\", "\\cache\\"]},
              "condition": "selection and not filter"})
    h = A.harden(r)
    for p in h["proposals"]:
        if p["from"].startswith("Image"):
            assert "cased" in p["to"]
        if p.get("accepted"):
            assert p["no_lost_detections"] == UNSAT
            new = compile_rule(p["hardened_rule"])
            assert solve(And(r.formula, Not(new.formula))).status == UNSAT
    # the contains|all item has a non-rooted value -> not rewritten at all
    assert not any(p["from"].startswith("TargetFilename") for p in h["proposals"])


def test_unsat_only_without_unknown():
    r = rule({"selection": {"Image|endswith": "\\a.exe", "CommandLine|expand": "%x%"},
              "condition": "selection and not selection"})
    assert solve(r.formula).status == UNSAT        # contradiction does not depend on the unsup atom
    r = rule({"selection": {"CommandLine|expand": "%x%"}, "condition": "selection"})
    assert solve(r.formula).status == UNKNOWN


def test_keyword_pseudo_field_never_gives_spurious_unsat():
    # 'a' and 'b' can sit in two different fields; one string with both always holds a..b or b..a
    r = rule({"k1": ["a"], "k2": ["b"], "n": ["a*b", "b*a"], "condition": "k1 and k2 and not n"})
    assert solve(r.formula).status != UNSAT
    real = {"F1": "a", "F2": "b"}
    assert matcher.evaluate(r.doc, real) is True


def test_negated_comparisons_admit_non_numeric_values():
    # not (x > 5) and not (x <= 5) is unsatisfiable over numbers, but 'abc' falsifies both
    r = rule({"a": {"Size|gt": 5}, "b": {"Size|lte": 5}, "p": {"Size|exists": True},
              "condition": "p and not a and not b"})
    res = solve(r.formula)
    assert res.status == SAT
    assert matcher.evaluate(r.doc, res.witness) is True


def test_escape_roundtrip():
    import random
    from ruleproof.sigma import escape_sigma_string, parse_sigma_string
    rng = random.Random(7)
    for _ in range(3000):
        t = "".join(rng.choice("ab\\*?") for _ in range(rng.randint(0, 8)))
        parts = parse_sigma_string(escape_sigma_string(t))
        assert all(p[0] == "c" for p in parts) and "".join(p[1] for p in parts) == t
    assert escape_sigma_string("C:\\Program Files\\x.exe") == "C:\\Program Files\\x.exe"


def test_distinct_unsupported_constructs_are_distinct_variables():
    # Found on SigmaHQ "Binary Padding - Linux": two different field-less '|all' keyword maps
    # compiled to equal unsupported atoms, so the solver "proved" an exclusion inert.
    import yaml as _y
    from ruleproof.sigma import compile_rule
    from ruleproof.structure import shadow_formula, exclusion_branches
    from ruleproof.solver import solve
    from ruleproof.logic import And, Not
    doc = _y.safe_load("""
title: t
logsource: {product: linux, service: auditd}
detection:
  selection_execve: {type: EXECVE}
  keywords_truncate: {'|all': [truncate, '-s']}
  keywords_dd: {'|all': [dd, 'if=']}
  keywords_filter: ['of=']
  condition: selection_execve and (keywords_truncate or (keywords_dd and not keywords_filter))
""")
    r = compile_rule(doc, "t.yml")
    sh = shadow_formula(r)
    (label, ast, bf, ids), = exclusion_branches(r)
    q = solve(And(sh, Not(r.formula), bf))
    assert q.status != "UNSAT"
