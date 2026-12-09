"""Regressions for the 1.0.0rc2 audit findings (docs/history/audit-1.0.0rc2.md)."""
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ruleproof import cli  # noqa: E402
from ruleproof.sigma import dump_rule, load_yaml_docs  # noqa: E402


def run(*args, cwd=None, env=None):
    environment = dict(os.environ, PYTHONPATH=str(ROOT / "src"), **(env or {}))
    return subprocess.run([sys.executable, "-m", "ruleproof", *args], cwd=cwd, env=environment,
                          check=False, capture_output=True, text=True, encoding="utf-8", timeout=120)


@pytest.fixture
def repo(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("Git review needs git")

    def git(*args):
        return subprocess.run(["git", "-C", str(tmp_path), *args], check=True,
                              capture_output=True, text=True, encoding="utf-8").stdout.strip()

    git("init", "-q")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "RuleProof Test")
    (tmp_path / "rules").mkdir()
    return tmp_path, git


BASE = """title: demo
id: 22222222-2222-2222-2222-222222222222
logsource: {product: windows, category: process_creation}
detection:
  sel:
    CommandLine|contains: 'evilthing'
  condition: sel
"""


def _commit(path, git, text, message, name="r.yml"):
    (path / "rules" / name).write_text(text)
    git("add", "-A")
    git("commit", "-q", "-m", message)


def test_explicit_flag_with_default_value_beats_the_policy(repo):
    path, git = repo
    _commit(path, git, BASE, "base")
    _commit(path, git, BASE.replace("condition: sel", "timeframe: 5m\n  condition: sel"), "head")
    (path / "policy.yml").write_text("review:\n  on_unknown: report\n")
    assert run("review", "--base", "HEAD~1", "--head", "HEAD", cwd=path).returncode == 3
    relaxed = run("review", "--base", "HEAD~1", "--head", "HEAD", "--config", "policy.yml", cwd=path)
    assert relaxed.returncode == 0                       # the policy applies when no flag is given
    explicit = run("review", "--base", "HEAD~1", "--head", "HEAD", "--config", "policy.yml",
                   "--on-unknown", "fail", cwd=path)
    assert explicit.returncode == 3, explicit.stdout
    abbreviated = run("review", "--base", "HEAD~1", "--head", "HEAD", "--config", "policy.yml",
                      "--on-unk=fail", cwd=path)
    assert abbreviated.returncode == 3


def test_undetermined_exclusion_analysis_is_not_a_clean_review(repo):
    path, git = repo
    _commit(path, git, BASE, "base")
    head = BASE.replace("  condition: sel\n", """  sel2:
    CommandLine|contains: 'otherthing'
  filter:
    ParentImage|endswith: '\\\\explorer.exe'
  keep:
    User: 'nobody-special'
  condition: sel or (sel2 and not (filter and not keep))
""")
    _commit(path, git, head, "head")
    result = run("review", "--base", "HEAD~1", "--head", "HEAD", "--sarif", cwd=path)
    rows = json.loads(run("review", "--base", "HEAD~1", "--head", "HEAD", "--json", cwd=path).stdout)["findings"]
    if not any((row.get("exclusion_change") or {}).get("undetermined") for row in rows):
        pytest.skip("exclusion analysis became decidable for this fixture")
    assert result.returncode == 3
    ids = [r["ruleId"] for run_ in json.loads(result.stdout)["runs"] for r in run_["results"]]
    assert "RP004" in ids


def test_event_bomb_is_refused_without_a_traceback(tmp_path):
    bomb = tmp_path / "bomb.jsonl.gz"
    with gzip.open(bomb, "wt") as stream:
        stream.write('{"a":1}\n' * 2_001)
    result = run("repair", str(ROOT / "examples" / "repair" / "raw_disk.yml"), "--benign", str(bomb),
                 "--max-events", "2000")
    assert result.returncode == 2
    assert "more than 2,000 events" in result.stderr and "Traceback" not in result.stderr


def test_internal_failures_never_exit_with_the_findings_code(monkeypatch, capsys):
    def boom(a):
        raise MemoryError

    monkeypatch.setattr(cli, "cmd_check", boom)
    parser = cli.build_parser

    def patched():
        p = parser()
        for action in p._subparsers._group_actions[0].choices.values():
            if action.get_default("f") is not None and action.prog.endswith(" check"):
                action.set_defaults(f=boom)
        return p

    monkeypatch.setattr(cli, "build_parser", patched)
    assert cli.main(["check", str(ROOT / "examples")]) == 3
    assert "undetermined" in capsys.readouterr().err


def test_repair_reports_unparsable_and_undetermined_rules_as_incomplete(tmp_path):
    broken = tmp_path / "broken.yml"
    broken.write_text("title: b\nlogsource: {category: process_creation, product: windows}\n"
                      "detection:\n  sel: {Image: a}\n  condition: sel and\n")
    assert run("repair", str(broken)).returncode == 3
    undetermined = tmp_path / "undet.yml"
    undetermined.write_text("title: undet\nlogsource: {product: windows, category: process_creation}\n"
                            "detection:\n  sel: {CommandLine|contains: evil}\n"
                            "  f: {ParentImage|expand: '%admin_parents%'}\n  condition: sel and not f\n")
    assert run("exclusions", str(undetermined)).returncode == 3
    assert run("repair", str(undetermined)).returncode == 3


def test_text_output_keeps_untrusted_fields_on_one_line(tmp_path):
    rule = tmp_path / "inj.yml"
    rule.write_text(dump_rule({"title": "Fake\r[scalar-v1] Totally fine: NO_EXCLUSIONS\nsecond",
                               "logsource": {"category": "process_creation", "product": "windows"},
                               "detection": {"sel": {"Image": "a"}, "condition": "sel"}}))
    out = run("check", str(rule)).stdout
    assert out.count("\n") == 1 and "\r" not in out
    assert "\\r[scalar-v1]" in out and "\\nsecond" in out


def _filesystem_accepts(directory, raw_name):
    try:
        probe = os.path.join(os.fsencode(directory), raw_name)
        open(probe, "wb").close()
        os.remove(probe)
        return True
    except OSError:          # Windows paths are Unicode; macOS APFS refuses non-UTF-8 names (EILSEQ)
        return False


def test_review_survives_non_utf8_file_names(repo, tmp_path):
    if os.name == "nt" or not _filesystem_accepts(tmp_path, b"probe\xff.yml"):
        pytest.skip("this filesystem cannot store a file name that is not valid UTF-8")
    path, git = repo
    _commit(path, git, BASE, "base")
    name = os.fsdecode(b"bad\xff.yml")
    _commit(path, git, BASE.replace("2222", "3333"), "head", name=name)
    result = run("review", "--base", "HEAD~1", "--head", "HEAD", cwd=path)
    assert result.returncode in (0, 1), result.stderr
    assert "bad\\xff.yml" in result.stdout


def test_removed_rule_is_reported_under_its_old_path(repo):
    path, git = repo
    _commit(path, git, BASE, "base", name="del.yml")
    (path / "rules" / "del.yml").unlink()
    _commit(path, git, BASE.replace("22222222-2222-2222-2222-222222222222", "44444444-4444-4444-4444-444444444444"),
            "head", name="new.yml")
    rows = json.loads(run("review", "--base", "HEAD~1", "--head", "HEAD", "--json", cwd=path).stdout)["findings"]
    removed = [row for row in rows if row["verdict"].startswith("REMOVED")]
    assert removed and all(row["path"].endswith("del.yml") for row in removed)


def test_upper_case_rule_extensions_are_reviewed(repo):
    path, git = repo
    _commit(path, git, BASE, "base", name="UPPER.YML")
    _commit(path, git, BASE.replace("'evilthing'", "['evilthing', 'more']"), "head", name="UPPER.YML")
    rows = json.loads(run("review", "--base", "HEAD~1", "--head", "HEAD", "--json", cwd=path).stdout)["findings"]
    assert [row["verdict"] for row in rows] == ["BROADENED"]


@pytest.mark.parametrize("text", ["0.0000001", "-0.000001", "1.50", "3.0", "12345678901234567890.5"])
def test_decimal_values_survive_the_repair_writer(text):
    doc = load_yaml_docs(f"a: {text}\n")[0]
    assert load_yaml_docs(dump_rule(doc)) == [doc]
    assert "E" not in dump_rule(doc)


def test_windash_and_encoding_modifiers_are_certifiable(tmp_path):
    from ruleproof import certificate as C
    dead = tmp_path / "dead.yml"
    dead.write_text(dump_rule({
        "title": "windash contradiction", "logsource": {"product": "windows"},
        "detection": {"sel": {"CommandLine|windash|contains": "-enc"},
                      "filter": {"CommandLine|contains": ["-enc", "/enc", "–enc", "—enc", "―enc"]},
                      "condition": "sel and not filter"}}), encoding="utf-8")
    proof = C.certify([str(dead)], "unsat")
    assert proof["schema"] == C.SCHEMA_V2
    C.verify(json.loads(C.serialize(proof)), [str(dead)], claim="unsat")
    live = tmp_path / "live.yml"
    live.write_text(dump_rule({
        "title": "one dash form left", "logsource": {"product": "windows"},
        "detection": {"sel": {"CommandLine|windash|contains": "-enc"},
                      "filter": {"CommandLine|contains": ["-enc", "/enc", "–enc", "—enc"]},
                      "condition": "sel and not filter"}}), encoding="utf-8")
    with pytest.raises(C.CertificateError, match="counterexample"):
        C.certify([str(live)], "unsat")
    encoded = tmp_path / "b64.yml"
    encoded.write_text(dump_rule({
        "title": "base64offset contradiction", "logsource": {"product": "windows"},
        "detection": {"sel": {"CommandLine|base64offset|contains": "abc"},
                      "filter": {"CommandLine|base64offset|contains": "abc"}, "condition": "sel and not filter"}}))
    C.verify(json.loads(C.serialize(C.certify([str(encoded)], "unsat"))), [str(encoded)], claim="unsat")


def test_logsource_change_reports_detection_logic_but_stays_undetermined():
    from ruleproof import analyses
    from ruleproof.sigma import compile_rule
    det = {"s": {"Image|endswith": "\\x.exe"}, "condition": "s"}
    old = compile_rule({"title": "a", "logsource": {"category": "process_creation"}, "detection": det})
    same = compile_rule({"title": "a", "logsource": {"category": "process_creation", "product": "windows"},
                         "detection": det})
    narrower = compile_rule({"title": "a", "logsource": {"product": "windows"},
                             "detection": {"s": {"Image|endswith": "\\x.exe", "User": "u"}, "condition": "s"}})
    result = analyses.diff(old, same)
    assert result["verdict"] == "UNDETERMINED"
    assert result["logsource_change"]["detection_logic"] == "EQUIVALENT"
    assert analyses.diff(old, narrower)["logsource_change"]["detection_logic"] == "NARROWED"


def test_modifier_on_a_search_identifier_is_refused_with_its_deployment_effect():
    from ruleproof.sigma import compile_rule
    rule = compile_rule({"title": "t", "logsource": {"product": "macos"},
                         "detection": {"select_find": {"Image": "/usr/bin/find"},
                                       "select_tree|endswith": {"Image": "/tree"}, "condition": "1 of select*"}})
    assert not rule.ok and "carries a modifier" in rule.error and "exactly" in rule.error


def _hostile(tmp_path, atoms, length, chars):
    """The certificate audit's resource attack: many long CJK wildcard patterns on one field and a
    proof that asks the checker to explore their product."""
    import random
    from ruleproof import certificate as C
    r = random.Random(1)
    alphabet = [chr(0x4E00 + i) for i in range(chars)]
    det = {f"s{i}": {"F|contains": "*".join(r.choice(alphabet) for _ in range(length))} for i in range(atoms)}
    det["condition"] = "all of s*"
    path = tmp_path / "big.yml"
    path.write_text(json.dumps({"title": "t", "detection": det}, ensure_ascii=False), encoding="utf-8")
    header, _, table = C._query_v2([str(path)], "unsat", "scalar-v1")
    tree = ["empty", "F"]
    for i in reversed(range(len(table.atoms))):
        tree = [i, 0, tree]
    return C, path, dict(header, proof=tree)


def test_oversized_emptiness_check_is_rejected_before_it_runs(tmp_path):
    C, path, proof = _hostile(tmp_path, atoms=100, length=400, chars=200)
    with pytest.raises(C.CertificateError, match="too large"):
        C.verify(json.loads(C.serialize(proof)), [str(path)], claim="unsat")


def test_verifier_has_its_own_deadline_off_the_main_thread(tmp_path):
    import threading
    import time
    C, path, proof = _hostile(tmp_path, atoms=40, length=120, chars=60)
    outcome = {}

    def run():
        start = time.monotonic()
        try:
            C.verify(json.loads(C.serialize(proof)), [str(path)], claim="unsat", max_seconds=0.5)
            outcome["result"] = "accepted"
        except C.CertificateError as exc:
            outcome["result"] = str(exc)
        outcome["seconds"] = time.monotonic() - start

    worker = threading.Thread(target=run)
    worker.start()
    worker.join(60)
    assert not worker.is_alive()
    assert outcome["result"] != "accepted" and outcome["seconds"] < 30


def test_certificate_headers_require_exact_json_types(tmp_path):
    from ruleproof import certificate as C
    dead = ROOT / "examples" / "comparison" / "dead_rule.yml"
    proof = C.certify([str(dead)], "unsat")
    C.verify(json.loads(C.serialize(proof)), [str(dead)], claim="unsat")
    if "atoms" in proof:
        forged = dict(proof, atoms=float(proof["atoms"]))
        with pytest.raises(C.CertificateError, match="header"):
            C.verify(forged, [str(dead)], claim="unsat")
    path = tmp_path / "nan.json"
    path.write_text(C.serialize(proof)[:-1] + ',"x":NaN}')
    with pytest.raises(C.CertificateError, match="JSON"):
        C.load_certificate(str(path))


def test_verify_requires_a_claim_and_rejects_unreadable_inputs(tmp_path):
    missing = run("verify", str(tmp_path / "none.json"), str(ROOT / "examples" / "comparison" / "dead_rule.yml"),
                  "--claim", "unsat")
    assert missing.returncode == 3
    no_claim = run("verify", str(tmp_path / "none.json"), str(ROOT / "examples" / "comparison" / "dead_rule.yml"))
    assert no_claim.returncode == 2 and "--claim" in no_claim.stderr


def test_non_canonical_modifier_spelling_is_unsupported_everywhere(tmp_path):
    from ruleproof import certificate as C, matcher
    from ruleproof.sigma import compile_rule
    from ruleproof import analyses
    for key in ("Image|Contains", "Image|CASED", "Image| contains"):
        doc = {"title": "t", "logsource": {"product": "p"}, "detection": {"s": {key: "x"}, "condition": "s"}}
        rule = compile_rule(doc)
        assert analyses.check(rule)["rule_satisfiable"]["status"] == "UNKNOWN", key
        assert matcher.evaluate(doc, {"Image": "x"}) is None
        path = tmp_path / "r.yml"
        path.write_text(dump_rule(doc))
        with pytest.raises(C.CertificateError):
            C.certify([str(path)], "unsat")


def test_malformed_collection_member_is_an_error_row(tmp_path):
    from ruleproof.sigma import load_rules
    path = tmp_path / "c.yml"
    path.write_text("action: global\nlogsource: {product: p}\ndetection: {s: {x: a}}\n---\n"
                    "title: m\ndetection: [1, 2]\n")
    rules = load_rules(str(path))
    assert rules and all(not r.ok for r in rules)


def test_assure_reports_skipped_overlap_rules_and_sarif(tmp_path):
    from ruleproof import report as R
    overlap = {"findings": [{"kind": "subsumed", "rule": {"path": "a.yml", "title": "a", "id": "1", "level": None},
                             "by": {"path": "b.yml", "title": "b", "id": "2", "level": None},
                             "meaning": "every event the rule matches is also matched by the other rule"}],
               "stats": {"undetermined": 0, "skipped": {"undetermined": 3}}, "undetermined_pairs": []}
    report = R.build([], [], overlap, scope={"rules": 2, "inputs": ["x"]})
    assert report["counts"].get("subsumed") == 1 and report["counts"].get("undetermined") == 1
    assert "redundant" not in report["counts"]
    sarif = run("assure", str(ROOT / "examples" / "overlap"), "--sarif", "--no-certify")
    data = json.loads(sarif.stdout)
    assert {r["ruleId"] for r in data["runs"][0]["results"]} >= {"RP007"}


@pytest.mark.skipif(os.name == "nt", reason="undecodable path bytes are a POSIX notion; Windows paths are Unicode")
def test_html_report_escapes_undecodable_path_bytes():
    from ruleproof import report as R
    import os
    path = os.fsdecode(b"rules/bad\xff.yml")
    report = R.build([{"path": path, "rule": "t", "id": "1", "rule_satisfiable": {"status": "UNSAT"}}], [], None,
                     scope={"rules": 1, "inputs": ["rules"]})
    page = R.render_html(report)
    assert "bad\\xff.yml" in page


def test_incomplete_redundancy_is_an_incomplete_check():
    from ruleproof import cli
    row = {"rule_satisfiable": {"status": "SAT"}, "redundancy_incomplete": True}
    assert cli._incomplete("check", row)


def _rule_text(rid, title, extra=""):
    return (f"title: {title}\nid: {rid}\nlevel: high\nlogsource: {{category: process_creation, product: windows}}\n"
            f"detection:\n  sel: {{CommandLine|contains: evil}}\n  condition: sel\n{extra}")


def test_overlap_ignores_pairs_that_a_sigma_filter_modifies(tmp_path):
    rid = "11111111-1111-4111-8111-111111111111"
    (tmp_path / "a.yml").write_text(_rule_text(rid, "a"))
    (tmp_path / "b.yml").write_text(_rule_text("22222222-2222-4222-8222-222222222222", "b"))
    (tmp_path / "filter_a.yml").write_text(
        f"title: f\nlogsource: {{category: process_creation, product: windows}}\n"
        f"filter:\n  rules: [{rid}]\n  selection: {{User: svc_backup}}\n  condition: not selection\n")
    out = run("overlap", str(tmp_path), "--json")
    data = json.loads(out.stdout)
    assert data["findings"] == [] and out.returncode == 3
    assert any("Sigma filter" in p["reason"] for p in data["undetermined_pairs"])


def test_overlap_with_unsupported_rules_is_incomplete(tmp_path):
    for name in ("a", "b"):
        (tmp_path / f"{name}.yml").write_text(
            "title: t\nlogsource: {product: p}\ndetection:\n  sel: {x: a}\n  timeframe: 5m\n  condition: sel\n")
    assert run("overlap", str(tmp_path)).returncode == 3


def test_assure_reports_incomplete_redundancy_as_undetermined():
    from ruleproof import report as R
    rows = [{"path": "r.yml", "rule": "r", "id": "1", "rule_satisfiable": {"status": "SAT"},
             "redundant_identifiers": {}, "redundancy_incomplete": True}]
    report = R.build(rows, [], None, scope={"rules": 1, "inputs": ["r.yml"]})
    assert report["counts"] == {"undetermined": 1}


def test_html_report_escapes_bidirectional_controls():
    from ruleproof import report as R
    rows = [{"path": "r.yml", "rule": "evil‮txt.exe", "id": "1", "rule_satisfiable": {"status": "UNSAT"}}]
    page = R.render_html(R.build(rows, [], None, scope={"rules": 1, "inputs": ["r.yml"]}))
    assert "‮" not in page and "\\u202e" in page


def test_condition_references_outside_pysigma_grammar_are_unsupported():
    from ruleproof.sigma import compile_rule
    from ruleproof import matcher
    doc = {"title": "t", "logsource": {"product": "p"},
           "detection": {"a.b": {"x": "1"}, "c": {"y": "2"}, "condition": "a.b and c"}}
    assert not compile_rule(doc).ok
    assert matcher.evaluate(doc, {"x": "1", "y": "2"}) is None
    via_pattern = dict(doc, detection={"filter_main_x.conf": {"x": "1"}, "sel": {"y": "2"},
                                       "condition": "sel and not 1 of filter_main_*"})
    assert compile_rule(via_pattern).ok


def test_review_flags_override_policy_findings_and_exclusions():
    from ruleproof import cli
    parser = cli.build_parser()
    argv = ["review", "--base", "HEAD", "--on-findings", "fail", "--exclusions"]
    a = parser.parse_args(argv)
    a._given = cli._given_options(a._parser, argv[1:])
    assert {"on_findings", "exclusions"} <= a._given


def test_redundancy_analysis_is_bounded_without_a_caller_deadline():
    import time
    from ruleproof import analyses
    from ruleproof.sigma import compile_rule
    det = {f"s{i}": {"F|contains": [f"{c}{i}{c}x" for c in "abcdefgh"]} for i in range(12)}
    det["condition"] = " or ".join(det)
    rule = compile_rule({"title": "t", "logsource": {"product": "p"}, "detection": det})
    start = time.monotonic()
    found, complete = analyses.redundant_identifiers(rule, None, share=0.5)
    assert time.monotonic() - start < analyses.REDUNDANCY_DEFAULT_SECONDS + 3
