"""Isolated worker execution: identical results, bounded memory and time, crash containment."""
import json
import os
import shutil
import subprocess
import sys

import pytest

from ruleproof import workers

ROOT = os.path.join(os.path.dirname(__file__), "..")
ENV = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"))
EXAMPLES = [os.path.join(ROOT, "examples", name) for name in ("rule_vss.yml", "rule_v1.yml", "rule_agent.yml")]
CFG = {"max_nodes": 200_000, "max_product_states": 50_000, "profile": None, "semantic_profile": "scalar-v1"}


def run(*args):
    p = subprocess.run([sys.executable, "-m", "ruleproof", *args], cwd=ROOT, env=ENV,
                       capture_output=True, text=True, encoding="utf-8", timeout=300)
    return p.returncode, p.stdout, p.stderr


def test_pooled_results_equal_in_process_results():
    for command in ("check", "exclusions"):
        code_a, out_a, _ = run(command, *EXAMPLES, "--json", "--no-fail")
        code_b, out_b, _ = run(command, *EXAMPLES, "--json", "--no-fail", "--jobs", "3")
        assert code_a == code_b and json.loads(out_a) == json.loads(out_b)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="address-space limits are Linux-specific here")
def test_memory_limit_failures_are_undetermined_not_crashes():
    # Each task tries to allocate 2 GiB under a 256 MiB address-space cap.
    rows = workers.run(EXAMPLES, "_hog", CFG, jobs=2, seconds=30, memory_mib=256, extra={"bytes": 2 << 30})
    assert len(rows) == len(EXAMPLES)
    assert all(r.get("verdict") == "UNDETERMINED" and "memory" in r.get("error", "").lower() for r in rows), rows


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="address-space limits are Linux-specific here")
def test_memory_capped_cli_run_never_reports_a_finding_it_did_not_compute():
    code, out, err = run("check", *EXAMPLES, "--json", "--memory-mib", "40")
    rows = json.loads(out)
    assert "Traceback" not in err and len(rows) == len(EXAMPLES)
    # Depending on the platform, 40 MiB is or is not enough; either every rule is analysed or the
    # failures are reported as undetermined with exit 3, never as findings.
    statuses = {r["rule_satisfiable"]["status"] for r in rows}
    assert code == (3 if "UNKNOWN" in statuses else 0)


def test_hard_file_deadline_kills_workers_and_terminates():
    import time
    started = time.monotonic()
    # time.sleep holds no Python bytecode boundary for the alarm-based limit to stop at a 30 s budget,
    # so only the parent's hard per-file deadline (3 s) can end these tasks.
    rows = workers.run(EXAMPLES, "_sleep", CFG, jobs=2, seconds=30, file_seconds=3, extra={"sleep": 60})
    assert time.monotonic() - started < 60
    assert [r["path"] for r in rows] == EXAMPLES
    assert all("worker limit" in r["error"] and r["verdict"] == "UNDETERMINED" for r in rows)


def test_repair_runs_through_the_worker_pool(tmp_path):
    rule = tmp_path / "raw.yml"
    shutil.copy(os.path.join(ROOT, "examples", "repair", "raw_disk.yml"), rule)
    code, out, _ = run("repair", str(rule), "--benign", os.path.join(ROOT, "examples", "repair", "benign.jsonl"),
                       "--json", "--jobs", "2")
    row, = json.loads(out)
    assert code == 0 and row["decision"] == "RECOMMEND" and row["recommended"] == "carve-out-unobserved"
