"""Deployment contract windows-sysmon (pySigma sysmon + windows-logsources pipelines)."""
import pytest

pytest.importorskip("sigma.pipelines.sysmon")
pytest.importorskip("sigma.pipelines.windows")

from ruleproof.contracts import ContractError, diff_under_contract, deploy  # noqa: E402

SYSMON_1 = {"title": "t", "logsource": {"product": "windows", "service": "sysmon"},
            "detection": {"sel": {"EventID": 1, "Image|endswith": "\\cmd.exe"}, "condition": "sel"}}
PROC = {"title": "t", "logsource": {"product": "windows", "category": "process_creation"},
        "detection": {"sel": {"Image|endswith": "\\cmd.exe"}, "condition": "sel"}}


def _with(doc, **changes):
    import copy
    d = copy.deepcopy(doc)
    for k, v in changes.items():
        d[k] = v
    return d


def test_migration_to_generic_category_is_equivalent():
    assert diff_under_contract(SYSMON_1, PROC, "windows-sysmon")["verdict"] == "EQUIVALENT"


def test_dropping_event_id_is_narrowed_with_witness():
    old = _with(SYSMON_1, detection={"sel": {"Image|endswith": "\\cmd.exe"}, "condition": "sel"})
    out = diff_under_contract(old, PROC, "windows-sysmon")
    assert out["verdict"] == "NARROWED"
    assert out["lost_detections"]["status"] == "SAT"


def test_registry_event_to_registry_set_narrows():
    det = {"sel": {"TargetObject|contains": "\\Run\\"}, "condition": "sel"}
    old = {"title": "t", "logsource": {"product": "windows", "category": "registry_event"}, "detection": det}
    new = {"title": "t", "logsource": {"product": "windows", "category": "registry_set"}, "detection": det}
    assert diff_under_contract(old, new, "windows-sysmon")["verdict"] == "NARROWED"


def test_unresolved_logsource_stays_undetermined():
    old = _with(PROC, logsource={"category": "webserver"})
    out = diff_under_contract(old, PROC, "windows-sysmon")
    assert out["verdict"] == "UNDETERMINED"
    assert "does not resolve" in out["reason"]


def test_rejected_rule_stays_undetermined():
    bad = _with(PROC, detection={"sel": {"Image|endsswith": "x"}, "condition": "sel"})
    assert diff_under_contract(bad, PROC, "windows-sysmon")["verdict"] == "UNDETERMINED"


def test_unknown_contract():
    with pytest.raises(ContractError):
        deploy(PROC, "splunk-everything")


def test_pysigma_serialisation_failure_is_undetermined_not_a_crash():
    # SigmaHQ history (sysmon_win10_sched_task_0day.yml): an empty `filter:` makes pySigma's
    # to_dict raise SigmaDetectionError; the contract must answer UNDETERMINED with the reason.
    old = _with(SYSMON_1, detection={"sel": {"EventID": 1, "Image": "schtasks.exe"},
                                     "filter": None, "condition": "sel"})
    out = diff_under_contract(old, PROC, "windows-sysmon")
    assert out["verdict"] == "UNDETERMINED"
    assert "pySigma rejected the rule" in out["reason"]
