"""Repair review: whole-rule proofs, defensive benefit, split benign impact and abstention."""
import json
import math
import os
import subprocess
import sys

import pytest

from ruleproof import matcher, repair
from ruleproof.sigma import compile_rule

ROOT = os.path.join(os.path.dirname(__file__), "..")
ENV = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"))


def raw_disk(filter_values=("C:\\Windows\\System32\\", "C:\\Program Files\\")):
    return compile_rule({"title": "raw disk fixture", "logsource": {"product": "windows", "category": "raw_access_thread"},
                         "detection": {"selection": {"Device|contains": "Harddisk"},
                                       "filter_main_generic": {"Image|startswith": list(filter_values)},
                                       "condition": "selection and not filter_main_generic"}})


def events(names):
    return [{"Device": "\\Device\\Harddisk0", "Image": "C:\\Windows\\System32\\" + n,
             "UtcTime": f"2020-01-01 00:00:{i:02d}"} for i, n in enumerate(names)]


BENIGN = events(["svchost.exe", "defrag.exe", "vds.exe", "svchost.exe",
                 "wbengine.exe", "svchost.exe", "SearchIndexer.exe", "vssvc.exe"])
BENIGN_LARGE = [dict(e, UtcTime=f"2020-01-01 00:{i // 60:02d}:{i % 60:02d}") for i, e in
                enumerate(events(["svchost.exe", "defrag.exe", "vds.exe", "wbengine.exe", "SearchIndexer.exe"] * 8))]


def test_exposure_metric_and_alert_budget_choose_the_frontier_candidate():
    result = repair.review(raw_disk(), BENIGN_LARGE)
    by_id = {c["id"]: c for c in result["candidates"]}
    assert result["baseline"]["catalogue_exposure"]["FREE"] == 24
    exact, carve, partial = by_id["evidence-exact"], by_id["carve-out"], by_id["carve-out-unobserved"]
    assert all(c["proofs"]["proven"] for c in (exact, carve, partial))
    # svchost.exe is benign in training and is a catalogued LOLBin. Keeping it excluded keeps
    # the minimum level at FREE but removes 23 of 24 catalogued abusable values.
    assert exact["defensive_benefit"]["branch_levels"]["filter_main_generic"] == {"before": "FREE", "after": "FREE"}
    assert exact["defensive_benefit"]["catalogue_exposure"]["FREE"]["after"] == 1
    assert carve["defensive_benefit"]["catalogue_exposure"]["FREE"]["after"] == 0
    assert carve["defensive_benefit"]["branch_levels"]["filter_main_generic"]["after"] == "PRIV"
    assert carve["benign"]["validation"]["new_alerts"] == 2          # re-enabled benign svchost
    assert partial["defensive_benefit"]["catalogue_exposure"]["FREE"]["after"] == 1
    assert partial["benign"]["validation"]["new_alerts"] == 0 and exact["benign"]["validation"]["new_alerts"] == 0
    # Equal benefit and cost: prefer the candidate that copies no training values.
    assert exact["training_values"] == 5 and partial["training_values"] == 0
    assert result["decision"] == "RECOMMEND" and result["recommended"] == "carve-out-unobserved"
    assert set(result["frontier"]) >= {"carve-out", "carve-out-unobserved"}
    doc = partial["document"]
    assert matcher.evaluate(doc, {"Device": "Harddisk1", "Image": "C:\\Windows\\System32\\certutil.exe"}) is True
    assert matcher.evaluate(doc, {"Device": "Harddisk1", "Image": "C:\\Windows\\System32\\svchost.exe"}) is False
    small = repair.review(raw_disk(), BENIGN)                         # two validation suppressions
    assert small["decision"] == "ANALYST_REVIEW" and "more benign evidence" in small["reasons"][0]


def test_review_abstains_without_benefit_and_defers_when_budget_is_unmet():
    rule = compile_rule({"title": "cmd filter", "logsource": {"product": "windows", "category": "process_creation"},
                         "detection": {"selection": {"CommandLine|contains": " -enc "},
                                       "filter": {"CommandLine|contains": "C:\\Program Files\\Vendor\\"},
                                       "condition": "selection and not filter"}})
    evs = [{"CommandLine": f"x -enc C:\\Program Files\\Vendor\\a{i}.exe", "Image": "C:\\Windows\\System32\\cmd.exe",
            "ParentImage": "C:\\Windows\\explorer.exe", "UtcTime": f"2020-01-01 00:00:{i:02d}"} for i in range(8)]
    result = repair.review(rule, evs)
    assert result["decision"] == "ABSTAIN" and result["recommended"] is None
    # Two validation events cannot bound the alert rate below 1%: defer to the analyst.
    strict = repair.review(raw_disk(), BENIGN, max_alert_rate=0.01)
    assert strict["decision"] == "ANALYST_REVIEW" and strict["recommended"] is None
    assert "budget" in strict["reasons"][0]


def test_unmeasured_impact_requires_analyst_review():
    result = repair.review(raw_disk(), [])
    assert result["decision"] == "ANALYST_REVIEW" and "unmeasured" in result["reasons"][0]


def test_whole_rule_proofs_reject_widening_and_out_of_scope_alerts():
    rule = raw_disk()
    widened = compile_rule(dict(rule.doc, detection=dict(rule.doc["detection"], filter_main_generic={"Image|startswith": "C:\\"})))
    proofs = repair.prove(rule, widened, {})
    assert proofs["preservation"] == "SAT" and not proofs["proven"]
    assert matcher.evaluate(rule.doc, proofs["lost_detection_example"]) is True
    broader = compile_rule(dict(rule.doc, detection=dict(rule.doc["detection"], condition="selection or not filter_main_generic")))
    proofs = repair.prove(rule, broader, {})
    assert proofs["confinement"] == "SAT" and not proofs["proven"]
    assert matcher.evaluate(rule.doc, proofs["outside_scope_example"], shadow=True) is False


def test_rate_bound_and_chronological_split():
    assert repair.rate_upper_bound(0, 0) is None
    assert math.isclose(repair.rate_upper_bound(0, 10), 1 - 0.05 ** 0.1, rel_tol=1e-6)
    assert repair.rate_upper_bound(10, 10) == 1.0
    assert repair.rate_upper_bound(1, 100) < repair.rate_upper_bound(2, 100) < repair.rate_upper_bound(2, 50)
    shuffled = list(reversed(BENIGN)) + [{"Image": "x"}]
    train, validation, test = repair.split_events(shuffled)
    assert [e.get("UtcTime") for e in train + validation + test][:8] == [e["UtcTime"] for e in BENIGN]
    assert test[-1] == {"Image": "x"} and len(train) + len(validation) + len(test) == len(shuffled)
    with pytest.raises(ValueError):
        repair.split_events(BENIGN, (0.5, 0.5, 0.5))


def test_cli_writes_only_an_explicitly_accepted_proven_candidate(tmp_path):
    from ruleproof.sigma import dump_rule
    rule_path = tmp_path / "raw.yml"
    rule_path.write_text(dump_rule(raw_disk().doc))
    benign = tmp_path / "benign.jsonl"
    benign.write_text("".join(json.dumps(e) + "\n" for e in BENIGN_LARGE))

    def run(*args):
        p = subprocess.run([sys.executable, "-m", "ruleproof", "repair", str(rule_path), "--benign", str(benign), *args],
                           cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", timeout=300)
        return p.returncode, p.stdout, p.stderr

    code, out, _ = run("--json")
    assert code == 0 and json.loads(out)[0]["decision"] == "RECOMMEND"
    assert not (tmp_path / "out").exists()
    code, _, err = run("--accept", "does-not-exist", "--out", str(tmp_path / "out"))
    assert code == 2 and "not a proven" in err
    code, out, _ = run("--accept", "evidence-exact", "--out", str(tmp_path / "out"))
    assert code == 0 and "differs from the recommendation" in out
    assert (tmp_path / "out" / "raw.yml").exists()
    proof = tmp_path / "out" / "raw.yml.preservation.json"
    assert proof.exists() and "preservation certificate" in out
    p = subprocess.run([sys.executable, "-m", "ruleproof", "verify", str(proof), str(rule_path),
                        str(tmp_path / "out" / "raw.yml"), "--claim", "subsumes"],
                       cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert p.returncode == 0 and json.loads(p.stdout)["verified"] is True
    code, _, err = run("--accept", "carve-out", "--out", str(tmp_path / "out"))
    assert code == 2                                    # never overwrites an existing file


def test_cli_escapes_terminal_controls_and_rejects_hostile_event_lines(tmp_path):
    rule = tmp_path / "r.yml"
    rule.write_text('title: "evil\\x1b]0;owned\\x07 \\u202etxt.exe"\nlogsource: {product: x}\n'
                    "detection: {s: {F: a}, condition: s}\n")
    p = subprocess.run([sys.executable, "-m", "ruleproof", "check", str(rule)], cwd=ROOT, env=ENV,
                       capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert "\x1b" not in p.stdout and "\u202e" not in p.stdout and "\\x1b" in p.stdout
    for name, content in (("deep.jsonl", "[" * 100000 + "]" * 100000 + "\n"), ("list.jsonl", "[1]\n"),
                          ("long.jsonl", '{"F": "' + "a" * 1_100_000 + '"}\n')):
        events = tmp_path / name
        events.write_text(content)
        p = subprocess.run([sys.executable, "-m", "ruleproof", "replay", str(rule), "--events", str(events)],
                           cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", timeout=120)
        assert p.returncode == 2 and "Traceback" not in p.stderr, (name, p.stderr[-300:])
