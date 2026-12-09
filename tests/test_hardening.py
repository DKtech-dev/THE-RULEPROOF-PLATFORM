"""Regression tests for the 1.0.0rc3 production-readiness review: hostile text, symbolic links,
unreadable inputs, worker deadlines, SARIF locations and limits."""
import json
import os
import subprocess

import pytest

from ruleproof import cli, workers
from ruleproof.sigma import load_rules
from ruleproof.text import json_safe, printable

RULE = "title: {title}\nlogsource: {{product: w}}\ndetection:\n  sel:\n    A: x\n  condition: sel\n"


def run_cli(argv, capsys):
    code = cli.main(argv)
    out = capsys.readouterr()
    return code, out.out, out.err


# H1: lone surrogates -------------------------------------------------------------------------
def test_printable_and_json_safe_escape_lone_surrogates():
    assert printable("a\ud800b") == "a\\ud800b"
    assert printable("bad\udcff") == "bad\\xff"            # undecodable file-name byte
    assert json_safe({"t\ud800": ["\udfff"]}) == {"t\\ud800": ["\\udfff"]}
    json.dumps(json_safe({"t": "\ud800"})).encode("utf-8")


@pytest.mark.parametrize("mode", [[], ["--sarif"], ["--json"]])
def test_lone_surrogate_title_does_not_abort_the_run(tmp_path, capsys, mode):
    (tmp_path / "a_ok.yml").write_text(RULE.format(title="fine"), encoding="utf-8")
    (tmp_path / "b_surr.yml").write_text('title: "\\ud800"\nlogsource: {product: w}\ndetection:\n'
                                         '  a: {A: x}\n  b: {A: y}\n  condition: a and b\n', encoding="utf-8")
    (tmp_path / "c_ok.yml").write_text(RULE.format(title="also fine"), encoding="utf-8")
    code, out, err = run_cli(["check", *mode, str(tmp_path)], capsys)
    assert code == 1, err                                     # the surrogate-titled rule is dead
    out.encode("utf-8")
    if mode != ["--sarif"]:
        assert "also fine" in out                             # later rules are still reported
    if mode:
        json.loads(out)
    assert "ud800" in out


def test_assure_html_renders_before_writing(tmp_path, capsys):
    (tmp_path / "rules").mkdir()
    (tmp_path / "rules" / "r.yml").write_text(
        'title: "\\ud800"\nlogsource: {product: w}\ndetection:\n  a: {A: x}\n  b: {A: y}\n  condition: a and b\n',
        encoding="utf-8")
    html = tmp_path / "out.html"
    code, out, err = run_cli(["assure", str(tmp_path / "rules"), "--html", str(html), "--on-unknown", "report"], capsys)
    assert code in (0, 1), err
    assert html.stat().st_size > 1000


# M1: symlinks and quoted file content -----------------------------------------------------------
@pytest.mark.skipif(not hasattr(os, "symlink") or os.name == "nt", reason="symlinks need privileges on Windows")
def test_directory_walk_skips_symlinks_and_errors_do_not_quote_content(tmp_path, capsys):
    secret = tmp_path / "secret.txt"
    secret.write_text("machine github.com login x password: ghp_SECRETTOKEN123: [\n", encoding="utf-8")
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "ok.yml").write_text(RULE.format(title="fine"), encoding="utf-8")
    os.symlink(secret, rules / "s.yml")
    os.symlink(tmp_path / "missing.yml", rules / "dangling.yml")
    code, out, err = run_cli(["check", "--sarif", str(rules)], capsys)
    assert "SECRET" not in out + err
    assert code == 0
    bad = tmp_path / "bad.yml"
    bad.write_text("title: x\npassword: hunter2-SECRET: [\n", encoding="utf-8")
    error = load_rules(str(bad))[0].error
    assert error.startswith("yaml:") and "SECRET" not in error and "line" in error


# M2: unreadable inputs ------------------------------------------------------------------------
def test_unreadable_file_is_undetermined_not_an_abort(tmp_path, capsys):
    (tmp_path / "ok.yml").write_text(RULE.format(title="fine"), encoding="utf-8")
    code, out, err = run_cli(["check", str(tmp_path / "ok.yml"), str(tmp_path / "missing.yml")], capsys)
    assert code == 3
    assert "fine" in out and "cannot read file" in out
    code, out, err = run_cli(["certify", str(tmp_path / "missing.yml"), "--claim", "unsat"], capsys)
    assert code == 3


# M3: worker deadline attributed to the right file ---------------------------------------------
@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs a FIFO")
def test_worker_deadline_blames_only_the_hanging_file(tmp_path):
    fifo = tmp_path / "a_fifo.yml"
    os.mkfifo(fifo)
    good = []
    for name in ("b_good.yml", "c_good.yml", "d_good.yml"):
        (tmp_path / name).write_text(RULE.format(title=name), encoding="utf-8")
        good.append(str(tmp_path / name))
    cfg = {"semantic_profile": "scalar-v1", "max_nodes": 200_000, "max_product_states": 50_000}
    rows = workers.run([str(fifo), *good], "check", cfg, jobs=1, seconds=30, file_seconds=3)
    by_path = {r["path"]: r for r in rows}
    assert "worker limit" in by_path[str(fifo)]["error"]
    for path in good:
        assert by_path[path].get("error") is None, by_path[path]


# L1-L3 -------------------------------------------------------------------------------------
def test_sarif_uris_are_percent_encoded(tmp_path, capsys):
    path = tmp_path / "a b#c%.yml"
    path.write_text('title: t\nlogsource: {product: w}\ndetection:\n  a: {A: x}\n  b: {A: y}\n  condition: a and b\n',
                    encoding="utf-8")
    code, out, err = run_cli(["check", "--sarif", str(path)], capsys)
    uri = json.loads(out)["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
    assert "a%20b%23c%25.yml" in uri and " " not in uri


def test_huge_durations_are_rejected_cleanly(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["check", "--rule-seconds", "1e10", str(tmp_path)])
    assert exc.value.code == 2


def test_policy_accepts_decimal_seconds(tmp_path, capsys):
    (tmp_path / "ok.yml").write_text(RULE.format(title="fine"), encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    policy = tmp_path / "policy.yml"
    policy.write_text("review:\n  rule_seconds: 2.5\n", encoding="utf-8")
    a = cli.build_parser().parse_args(["review", "--repo", str(tmp_path), "--base", "HEAD", "--config", str(policy)])
    cli._apply_policy(a, set())
    assert a.rule_seconds == 2.5


def test_text_error_rows_name_the_file(tmp_path, capsys):
    bad = tmp_path / "broken.yml"
    bad.write_text("title: [\n", encoding="utf-8")
    code, out, err = run_cli(["check", str(bad)], capsys)
    assert code == 3 and "broken.yml" in out
