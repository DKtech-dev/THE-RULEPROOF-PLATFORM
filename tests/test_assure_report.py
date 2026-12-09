"""The assure command and its offline HTML report."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    return subprocess.run([sys.executable, "-m", "ruleproof", *args], capture_output=True, text=True, encoding="utf-8",
                          env=env, timeout=300)


def test_assure_reports_every_analysis_with_evidence_labels(tmp_path):
    html = tmp_path / "report.html"
    result = run("assure", str(ROOT / "examples"), "--json", "--html", str(html))
    assert result.returncode == 3                     # one rule is undetermined, and that is never a pass
    report = json.loads(result.stdout)
    assert report["schema"] == "ruleproof-assurance-report-v1"
    kinds = {f["kind"] for f in report["findings"]}
    assert {"dead-rule", "exclusion-evasion", "duplicate", "redundant", "undetermined"} <= kinds
    assert report["certificate_coverage"]["dead_rules"] == report["certificate_coverage"]["certified"] == 2
    assert all(f["evidence"] in ("PROVEN", "CERTIFIED", "WITNESSED", "POSSIBLE", "UNDETERMINED")
               for f in report["findings"])
    assert all(f["witness"] for f in report["findings"] if f["kind"] == "exclusion-evasion")
    page = html.read_text()
    assert "http://" not in page and "https://" not in page   # offline: no external resources


def test_on_unknown_report_exits_by_findings_only(tmp_path):
    result = run("assure", str(ROOT / "examples"), "--on-unknown", "report", "--no-overlap")
    assert result.returncode == 1


def test_html_report_escapes_untrusted_rule_content(tmp_path):
    rule = tmp_path / "hostile.yml"
    rule.write_text('title: "<script>alert(1)</script><img src=x onerror=alert(2)>"\n'
                    "logsource: {category: process_creation, product: windows}\n"
                    'detection:\n  sel: {Image: "</pre><b>x"}\n  other: {Image: "y"}\n'
                    "  condition: sel and other\n")
    html = tmp_path / "r.html"
    run("assure", str(rule), "--html", str(html), "--no-overlap")
    page = html.read_text()
    body = page.split("<script>")[0]                  # everything before the report's own script
    assert "<script>alert" not in page and "<img" not in body and "<b>x" not in body
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert len(re.findall(r"<script>", page)) == 1
