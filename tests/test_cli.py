import json, os, subprocess, sys
HERE = os.path.dirname(__file__)
ROOT = os.path.join(HERE, "..")
ENV = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"))


def run(*args):
    p = subprocess.run([sys.executable, "-m", "ruleproof", *args], cwd=ROOT, env=ENV,
                       capture_output=True, text=True, encoding="utf-8", timeout=300)
    return p.returncode, p.stdout


def test_exclusions_exit_and_json():
    code, out = run("exclusions", "examples/rule_vss.yml", "--json")
    assert code == 1
    r = json.loads(out)[0]
    assert r["verdict"] == "EVADABLE_FREE"
    caps = {b["branch"]: b["capability"] for b in r["branches"]}
    assert caps["filter_main_null"] == "FORGE"


def test_diff_narrowed():
    code, out = run("diff", "examples/rule_v1.yml", "examples/rule_v2.yml", "--json")
    assert code == 1 and json.loads(out)[0]["verdict"] == "NARROWED"


def test_sarif_shape():
    # The backup-agent example is complete but cannot be refuted at FREE under the capability
    # bound: it is reported as a note, not as a failure or an incomplete analysis.
    code, out = run("exclusions", "examples", "--sarif", "--no-fail")
    s = json.loads(out)
    assert code == 0 and s["version"] == "2.1.0" and s["runs"][0]["results"]
    levels = {(r["ruleId"], r["level"]) for r in s["runs"][0]["results"]}
    assert levels == {("RP002", "warning"), ("RP005", "note")}


def test_unknown_is_visible_in_sarif_and_exit_status():
    code, out = run("check", "examples/rule_v1.yml", "--max-nodes", "0", "--sarif", "--no-fail")
    assert code == 3
    result, = json.loads(out)["runs"][0]["results"]
    assert result["ruleId"] == "RP004"


def test_wall_timeout_is_undetermined(tmp_path):
    rule = tmp_path / "sample.yml"
    rule.write_text("detection: {s: {Mark: sample}, condition: s}")
    code, out = run("check", str(rule), "--rule-seconds", "0.000000001", "--json")
    assert code == 3
    assert json.loads(out)[0]["rule_satisfiable"]["status"] == "UNKNOWN"


def test_harden_preserves_other_yaml_documents_and_exact_decimal(tmp_path):
    from decimal import Decimal
    from ruleproof.sigma import load_yaml_docs

    source = tmp_path / "rules.yml"
    source.write_text("""title: sample
logsource: {product: windows}
detection:
  s: {Mark: sample}
  f: {Path|contains: /demo/}
  condition: s and not f
---
title: untouched
detection:
  s: {N|gt: 0.1000000000000000000001, Label: '1e100', Switch: 'on'}
  condition: s
""")
    original = source.read_bytes()
    dest = tmp_path / "output"
    code, out = run("harden", str(source), "--out", str(dest), "--json")
    assert code == 0, out
    repaired, untouched = load_yaml_docs((dest / source.name).read_text())
    assert repaired["detection"]["f"] == {"Path|startswith": "/demo/"}
    # Kept with its exact spelling; YAML 1.1 would read the float 0.1 (independent review D3).
    assert str(untouched["detection"]["s"]["N|gt"]) == "0.1000000000000000000001"
    assert untouched["detection"]["s"]["N|gt"].ours == Decimal("0.1000000000000000000001")
    assert untouched["detection"]["s"]["Label"] == "1e100"
    assert untouched["detection"]["s"]["Switch"] == "on"
    assert source.read_bytes() == original
    code, _ = run("harden", str(source), "--out", str(tmp_path), "--json")
    assert code == 2
    assert source.read_bytes() == original


def test_sqlite_skips_keyword_scope_without_claiming_clean(tmp_path):
    import pytest

    pytest.importorskip("sigma.backends.sqlite.strict")
    source = tmp_path / "keyword.yml"
    source.write_text("detection: {s: [sample], condition: s}")
    code, out = run("xcheck", str(source), "--json")
    assert code == 3
    assert "skip" in json.loads(out)[0]
