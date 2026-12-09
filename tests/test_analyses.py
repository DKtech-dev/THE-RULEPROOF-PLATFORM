from ruleproof.sigma import compile_rule
from ruleproof import analyses as A, matcher
from ruleproof.solver import UNSAT, SAT


def rule(det, cat="process_creation"):
    return compile_rule({"title": "t", "id": "x", "logsource": {"product": "windows", "category": cat},
                         "detection": det})


def test_diff_verdicts():
    a = rule({"s": {"Image|endswith": "\\cmd.exe"}, "condition": "s"})
    b = rule({"s": {"Image|endswith": ["\\cmd.exe", "\\pwsh.exe"]}, "condition": "s"})
    c = rule({"s": {"Image|endswith": "\\CMD.EXE"}, "condition": "s"})
    d = rule({"s": {"Image|endswith": "\\pwsh.exe"}, "condition": "s"})
    assert A.diff(a, b)["verdict"] == "BROADENED"
    assert A.diff(b, a)["verdict"] == "NARROWED"
    assert A.diff(a, c)["verdict"] == "EQUIVALENT"      # Sigma is case-insensitive
    assert A.diff(a, d)["verdict"] == "CHANGED"
    w = A.diff(b, a)["lost_detections"]["witness"]
    assert matcher.evaluate(b.doc, w) and not matcher.evaluate(a.doc, w)


def test_subsumption():
    a = rule({"s": {"Image": "C:\\Windows\\System32\\cmd.exe"}, "condition": "s"})
    b = rule({"s": {"Image|endswith": "\\cmd.exe"}, "condition": "s"})
    assert A.subsumes(a, b).status == UNSAT        # A ⇒ B proven
    assert A.subsumes(b, a).status == SAT


def test_dead_identifier_detected():
    r = rule({"s": {"Image|endswith": "\\cmd.exe"},
              "dead": {"Image|startswith": "C:\\a", "Image|endswith": "\\cmd.exe", "Image": "D:\\x"},
              "condition": "s or dead"})
    c = A.check(r)
    assert "dead" in c["unsatisfiable_identifiers"]


def test_profile_presence_blocks_absent_field_evasion():
    # Image is always emitted for image_load: an 'Image: null' exclusion needs a FORGE attacker
    r = rule({"s": {"ImageLoaded|endswith": "\\x.dll"}, "f": {"Image": None},
              "condition": "s and not f"}, cat="image_load")
    b = A.exclusions(r)["branches"][0]
    assert b["suppresses_hits"]["status"] == SAT
    assert b["capability"] == "FORGE"


def test_lolbin_exclusion_is_free_but_programdata_is_unpriv():
    # A catalogued LOLBIN exclusion is witnessed at FREE with every lower level vacuous.
    r = rule({"s": {"CommandLine|contains": "evil"},
              "f1": {"Image|endswith": "\\rundll32.exe"},
              "condition": "s and not f1"})
    assert A.exclusions(r)["branches"][0]["capability"] == "FREE"
    # The catalogue witnesses ProgramData at UNPRIV (a dropped binary). FREE is not refuted:
    # the capability bound does not restrict paths, because a standard user can launch any
    # binary already installed there. The minimum is therefore undetermined, not UNPRIV.
    r = rule({"s": {"CommandLine|contains": "evil"},
              "f1": {"Image|startswith": "C:\\ProgramData\\Vendor\\"},
              "condition": "s and not f1"})
    b = A.exclusions(r)["branches"][0]
    assert b["witnessed_level"] == "UNPRIV" and b["capability"] is None
    assert b["level_statuses"]["FREE"] == "POSSIBLE" and b["possible_level"] == "FREE"
    r = rule({"s": {"CommandLine|contains": "evil"},
              "f1": {"Image": "C:\\Program Files\\Vendor\\agent.exe"},
              "condition": "s and not f1"})
    result = A.exclusions(r)
    b = result["branches"][0]
    assert b["witnessed_level"] == "PRIV" and b["capability"] is None and b["lower_levels_undecided"]
    assert result["verdict"] == "POSSIBLY_EVADABLE_FREE" and result["lowest_unrefuted_level"] == "FREE"
    assert matcher.evaluate(r.doc, b["possible_witness"]) is False


def test_evidence_hardening_is_proof_checked_and_narrows():
    r = rule({"s": {"CommandLine|contains": "evil"},
              "f": {"Image|endswith": "\\agent.exe"},
              "condition": "s and not f"})
    evs = [{"CommandLine": "evil x", "Image": "C:\\Program Files\\Vendor\\agent.exe"}]
    h = A.harden_from_evidence(r, evs)
    assert h["accepted"] and h["no_lost_detections"] == UNSAT
    # The repair removes the catalogued UNPRIV route (a dropped agent.exe in a user path) but
    # a FREE attacker can still launch the installed agent, so resistance is not certified.
    assert h["exclusion_before"]["witnessed_levels"] == {"f": "UNPRIV"}
    assert h["exclusion_after"]["witnessed_levels"] == {"f": "PRIV"}
    assert h["exclusion_verdict_after"] == "POSSIBLY_EVADABLE_FREE"
    assert h["exclusion_after"]["lowest_unrefuted_level"] == "FREE"
    fp = h["false_positive_impact"]
    assert fp["adds_alerts_on_previously_excluded_events"] and fp["measured"] and fp["benign_new_alerts"] == 0
    nd = h["hardened_rule"]
    assert matcher.evaluate(nd, evs[0]) is False                       # still suppressed
    assert matcher.evaluate(nd, {"CommandLine": "evil", "Image": "C:\\Users\\u\\agent.exe"}) is True


def test_evidence_values_are_escaped():
    r = rule({"s": {"CommandLine|contains": "evil"}, "f": {"Image|endswith": "\\a.exe"},
              "condition": "s and not f"})
    evs = [{"CommandLine": "evil", "Image": "C:\\we*ird?\\a.exe"}]
    h = A.harden_from_evidence(r, evs)
    nd = h["hardened_rule"]
    assert matcher.evaluate(nd, evs[0]) is False
    assert matcher.evaluate(nd, {"CommandLine": "evil", "Image": "C:\\weXirdY\\a.exe"}) is True
