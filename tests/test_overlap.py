"""Repository-wide overlap: duplicate and subsumed rules, checked against exhaustive replay."""
import itertools
import json
import os
from pathlib import Path
import random
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ruleproof import analyses, matcher  # noqa: E402
from ruleproof.overlap import classify, overlap  # noqa: E402
from ruleproof.sigma import compile_rule, load_rules  # noqa: E402

EXAMPLES = ROOT / "examples" / "overlap"


def test_examples_find_a_structural_rewrite_and_a_redundant_rule():
    rules = [r for p in sorted(EXAMPLES.glob("*.yml")) for r in load_rules(str(p))]
    result = overlap(rules)
    found = {(Path(f["rule"]["path"]).name, Path(f["by"]["path"]).name, f["kind"]) for f in result["findings"]}
    assert found == {("broad_cmd.yml", "rewritten_broad.yml", "duplicate"),
                     ("specific_cmd.yml", "broad_cmd.yml", "redundant"),
                     ("specific_cmd.yml", "rewritten_broad.yml", "redundant")}
    assert result["stats"]["undetermined"] == 0


def test_cli_certifies_every_example_finding():
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    out = subprocess.run([sys.executable, "-m", "ruleproof", "overlap", str(EXAMPLES), "--certify", "--json"],
                         capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
    assert out.returncode == 1
    findings = json.loads(out.stdout)["findings"]
    assert findings and all(c["verified"] for f in findings for c in f["certificate"])


def test_classification():
    assert classify("high", "low", False) == "refinement"
    assert classify("medium", "high", False) == "redundant"
    assert classify("medium", "medium", False) == "redundant"
    assert classify(None, "high", False) == "subsumed"
    assert classify("low", "high", True) == "duplicate"


FIELD_VALUES = ["a", "A", "ab", "ba", "b", "", None]
SHAPES = [{"F": "a"}, {"F": ["a", "b"]}, {"F|contains": "a"}, {"F|startswith": "a"}, {"F|endswith": "b"},
          {"G": "b"}, {"G|contains": "b"}, {"F": "a", "G": "b"}, {"F|cased": "A"}, {"F": None}]


def _random_rule(r, i):
    det = {f"s{k}": r.choice(SHAPES) for k in range(r.randint(1, 3))}
    names = list(det)
    terms = [("not " if r.random() < 0.25 else "") + n for n in names]
    det["condition"] = r.choice([" and ", " or "]).join(terms)
    return compile_rule({"title": f"r{i}", "logsource": {"category": "test"}, "detection": det}, f"r{i}.yml")


def _events():
    for f, g in itertools.product(FIELD_VALUES + ["missing"], repeat=2):
        event = {}
        if f != "missing":
            event["F"] = f
        if g != "missing":
            event["G"] = g
        yield event


def test_random_rule_sets_agree_with_exhaustive_replay():
    """Every reported subsumption holds on all events of a finite domain, and every pair that is
    subsumed on that domain is either reported or was refuted by an event outside the domain
    (checked by replaying the solver's counterexample)."""
    r = random.Random(20261130)
    events = list(_events())
    checked = refuted = 0
    for trial in range(40):
        rules = [_random_rule(r, i) for i in range(6)]
        result = overlap(rules)
        reported = {(f["rule"]["path"], f["by"]["path"]) for f in result["findings"]}
        reported |= {(f["by"]["path"], f["rule"]["path"]) for f in result["findings"] if f["kind"] == "duplicate"}
        live = [x for x in rules if x.ok and any(matcher.evaluate(x.doc, e) for e in events)]
        for a, b in itertools.permutations(live, 2):
            outcomes = [(matcher.evaluate(a.doc, e), matcher.evaluate(b.doc, e)) for e in events]
            if (a.path, b.path) in reported:
                assert all(not ma or mb for ma, mb in outcomes), (trial, a.doc, b.doc)
                checked += 1
            elif result["stats"]["undetermined"] == 0:
                counter = analyses.subsumes(a, b)
                assert counter.status == "SAT", (trial, a.doc, b.doc)
                assert matcher.evaluate(a.doc, counter.witness) and not matcher.evaluate(b.doc, counter.witness)
                refuted += 1
    assert checked > 20 and refuted > 200
