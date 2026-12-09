import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def repo(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("Git review needs git")

    def git(*args):
        return subprocess.run(["git", "-C", str(tmp_path), *args], check=True,
                              capture_output=True, text=True, encoding="utf-8").stdout.strip()

    git("init")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "RuleProof Test")
    return tmp_path, git


def run(*args, cwd):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    return subprocess.run([sys.executable, "-m", "ruleproof", *args], cwd=cwd, env=env,
                          check=False, capture_output=True, text=True, encoding="utf-8", timeout=40)


def test_git_review_diff_add_remove_rename_and_scope(repo):
    path, git = repo
    rules = path / "rules"
    rules.mkdir()
    original = "title: Sample\ndetection: {s: {Color: [blue, green]}, condition: s}\n"
    narrow = "title: Sample\ndetection: {s: {Color: blue}, condition: s}\n"
    (rules / "keep space.yml").write_text(original)
    (rules / "remove.yml").write_text(narrow)
    (rules / "move.yml").write_text(original)
    git("add", ".")
    git("commit", "-m", "base")
    base = git("rev-parse", "HEAD")

    (rules / "keep space.yml").write_text(narrow)
    (rules / "remove.yml").unlink()
    (rules / "move.yml").rename(rules / "moved.yml")
    (rules / "add.yml").write_text("title: Addition\ndetection: {s: {Color: red}, condition: s}\n")
    (path / "workflow.yml").write_text("test: unrelated\n")
    git("add", ".")
    git("commit", "-m", "head")
    (rules / "keep space.yml").write_text("dirty: ignore working tree\n")
    args = ("review", "--base", base, "--pathspec", "rules")
    review = run(*args, "--json", cwd=path)
    assert review.returncode == 1, review.stderr
    results = json.loads(review.stdout)
    assert results["base"] == base and results["changed_files"] == 4
    by_path = {row["path"]: row for row in results["findings"]}
    assert by_path["rules/keep space.yml"]["verdict"] == "NARROWED"
    assert by_path["rules/keep space.yml"]["lost_detections"]["witness_confirmed"]
    assert by_path["rules/remove.yml"]["verdict"] == "REMOVED"
    assert by_path["rules/moved.yml"]["verdict"] == "EQUIVALENT"
    assert by_path["rules/add.yml"]["verdict"] == "ADDED"
    report = run(*args, "--sarif", "--no-fail", cwd=path)
    assert report.returncode == 0, report.stderr
    annotations = json.loads(report.stdout)["runs"][0]["results"]
    assert {item["ruleId"] for item in annotations} == {"RP003"}
    assert any("keep%20space.yml" in str(item) for item in annotations)


def test_review_cancellation_and_unsupported_scope_fail_closed(repo):
    path, git = repo
    rule = path / "a.yml"
    rule.write_text("detection: {s: {Color: blue}, condition: s}\n")
    git("add", ".")
    git("commit", "-m", "base")
    base = git("rev-parse", "HEAD")
    rule.write_text("detection: {s: {Color|fieldref: Alt}, condition: s}\n")
    git("add", ".")
    git("commit", "-m", "head")
    args = ("review", "--base", base, "--json")
    timed = run(*args, "--rule-seconds", "0.0001", cwd=path)
    assert timed.returncode == 3, timed.stderr
    assert "wall-clock budget" in json.loads(timed.stdout)["findings"][0]["error"]
    denied = run(*args, cwd=path)
    assert denied.returncode == 3
    report = run(*args, "--on-unknown", "report", cwd=path)
    assert report.returncode == 0
    assert json.loads(report.stdout)["findings"][0]["verdict"] == "UNDETERMINED"


def test_certificate_cli_and_indexed_scope(repo):
    path, _ = repo
    rule = path / "dead.yml"
    rule.write_text("detection: {s: {Color|cased|all: [red, blue]}, condition: s}\n")
    exported = run("certify", str(rule), cwd=path)
    assert exported.returncode == 0, exported.stderr
    proof = path / "proof.json"
    proof.write_text(exported.stdout)
    verified = run("verify", str(proof), str(rule), "--claim", "unsat", cwd=path)
    assert verified.returncode == 0 and json.loads(verified.stdout)["verified"]
    indexed = run("check", str(rule), "--semantic-profile", "indexed-values-v1", "--json", cwd=path)
    assert indexed.returncode == 0
    result, = json.loads(indexed.stdout)
    assert result["semantic_profile"] == "indexed-values-v1"
    assert result["rule_satisfiable"]["witness_confirmed"]


def test_review_flags_a_change_that_introduces_a_catalogued_evasion(repo):
    path, git = repo
    rules = path / "rules"
    rules.mkdir()
    base_rule = ("title: Encoded PowerShell\nid: 4b9c0a3e-0000-4000-8000-000000000001\n"
                 "logsource: {product: windows, category: process_creation}\n"
                 "detection:\n  selection: {CommandLine|contains: ' -enc '}\n  condition: selection\n")
    (rules / "enc.yml").write_text(base_rule)
    git("add", ".")
    git("commit", "-m", "base")
    base = git("rev-parse", "HEAD")
    weakened = base_rule.replace("  condition: selection\n",
                                 "  filter: {ParentImage|endswith: '\\\\explorer.exe'}\n"
                                 "  condition: selection and not filter\n")
    (rules / "enc.yml").write_text(weakened)
    git("commit", "-am", "tune false positives")
    proc = run("review", "--base", base, "--json", cwd=path)
    assert proc.returncode == 1, proc.stderr
    row, = json.loads(proc.stdout)["findings"]
    assert row["verdict"] == "NARROWED"
    change = row["exclusion_change"]
    assert change["regressed"] and change["after"] == "EVADABLE_FREE" and change["level"] == "FREE"
    assert change["evasion_witness"]["ParentImage"].lower().endswith("explorer.exe")
    sarif = json.loads(run("review", "--base", base, "--sarif", "--no-fail", cwd=path).stdout)
    assert "RP006" in {r["ruleId"] for run_ in sarif["runs"] for r in run_["results"]}
    policy = path / ".ruleproof.yml"
    policy.write_text("review:\n  on_findings: report\n  exclusions: false\n  pathspec: ['rules']\n")
    proc = run("review", "--base", base, "--config", str(policy), "--json", cwd=path)
    result = json.loads(proc.stdout)
    assert proc.returncode == 0 and "exclusion_change" not in result["findings"][0]
    assert result["policy"]["config_keys"] == ["exclusions", "on_findings", "pathspec"]
    policy.write_text("review:\n  unknown_key: 1\n")
    assert run("review", "--base", base, "--config", str(policy), cwd=path).returncode == 2
