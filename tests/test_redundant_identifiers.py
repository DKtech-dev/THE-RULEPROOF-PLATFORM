"""Redundant search identifiers: selections whose value never changes whether the rule matches."""
import itertools
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "experiments"))

from ruleproof import analyses, matcher  # noqa: E402
from ruleproof.sigma import compile_rule  # noqa: E402
from exp_redundancy import _rewritten  # noqa: E402


def rule(det):
    return compile_rule({"title": "t", "logsource": {"product": "p"}, "detection": det})


def test_glob_that_captures_a_required_selection_makes_the_alternatives_inert():
    # The pattern of a SigmaHQ rule: '1 of selection_parent_*' also matches selection_parent_ext,
    # which the condition requires anyway, so the path selections have no effect.
    r = rule({"selection_parent_ext": {"P|contains": ".bat"},
              "selection_parent_path": {"P|contains": "\\Temp\\"},
              "selection_cli": {"I|endswith": "\\x.exe"},
              "condition": "1 of selection_parent_* and selection_parent_ext and selection_cli"})
    assert analyses.check(r)["redundant_identifiers"] == {"selection_parent_path": "both"}


def test_implied_conjunct_and_covered_disjunct():
    implied = rule({"a": {"F|startswith": "ab"}, "b": {"F|startswith": "a"}, "condition": "a and b"})
    assert analyses.check(implied)["redundant_identifiers"] == {"b": "true"}
    covered = rule({"a": {"F|startswith": "ab"}, "b": {"F|startswith": "a"}, "condition": "a or b"})
    assert analyses.check(covered)["redundant_identifiers"] == {"a": "false"}


def test_independent_selections_are_not_reported():
    r = rule({"a": {"F": "x"}, "b": {"G": "y"}, "condition": "a and not b"})
    assert analyses.check(r)["redundant_identifiers"] == {}


SHAPES = [{"F": "a"}, {"F": ["a", "b"]}, {"F|contains": "a"}, {"F|startswith": "a"}, {"F|endswith": "b"},
          {"G": "b"}, {"G|contains": "b"}, {"F": "a", "G": "b"}, {"F": None}, {"F|startswith": "ab"}]
VALUES = ["a", "ab", "b", "ba", "", None, "missing"]


def _events():
    for f, g in itertools.product(VALUES, repeat=2):
        event = {"RuleproofConstant": None}
        if f != "missing":
            event["F"] = f
        if g != "missing":
            event["G"] = g
        yield event
        yield {k: v for k, v in event.items() if k != "RuleproofConstant"}


def test_reported_redundancy_holds_on_every_event_of_a_finite_domain():
    r = random.Random(7)
    events = list(_events())
    checked = 0
    for _ in range(250):
        det = {f"s{i}": r.choice(SHAPES) for i in range(r.randint(2, 4))}
        names = list(det)
        terms = [("not " if r.random() < 0.2 else "") + n for n in names]
        det["condition"] = r.choice([" and ", " or "]).join(terms) if r.random() < 0.6 else \
            f"({terms[0]} or {terms[1]}) and " + " and ".join(terms[2:] or [terms[0]])
        compiled = rule(det)
        if not compiled.ok:
            continue
        out = analyses.check(compiled)
        for name, how in (out.get("redundant_identifiers") or {}).items():
            for constant in ([True, False] if how == "both" else [how == "true"]):
                variant = _rewritten(compiled.doc, name, constant)
                for event in events:
                    assert matcher.evaluate(compiled.doc, event) == matcher.evaluate(variant, event), (det, name, how, event)
                checked += 1
    assert checked > 30
