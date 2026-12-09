"""Sigma rule collections (action: global / reset / repeat) against pySigma's own merging.

The defect this guards against: each YAML document was analysed alone, so a member whose
global document adds a selection or overrides its condition could be reported dead (a false
UNSAT) although pySigma deploys a rule that matches events.
"""
import itertools
from pathlib import Path
import sqlite3
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ruleproof import analyses, matcher  # noqa: E402
from ruleproof.sigma import compile_rule, expand_collection, load_rules, load_yaml_docs  # noqa: E402

COLLECTIONS = {
    "global-adds-selection": """
action: global
title: Global part
logsource: {product: p}
detection:
  sel_extra: {x: z}
  condition: 1 of sel*
---
title: Member
logsource: {product: p}
detection:
  sel_main: {x: a}
  filter: {x: a}
  condition: 1 of sel* and not filter
""",
    "global-selection-member-condition": """
action: global
logsource: {product: p}
detection:
  sel_extra: {x: z}
---
title: Member
logsource: {product: p}
detection:
  sel_main: {x: a}
  filter: {x: a}
  condition: 1 of sel* and not filter
""",
    "global-narrows-to-dead": """
action: global
title: Global
logsource: {product: p}
detection:
  sel: {x|exists: false}
---
title: Member
logsource: {product: p}
detection:
  sel: {x: a}
  condition: sel
""",
    "repeat-and-reset": """
action: global
logsource: {product: p}
detection:
  base: {y: b}
---
title: First
detection:
  sel: {x: a}
  condition: sel and base
---
action: repeat
title: Second
detection:
  sel: {x: z}
---
action: reset
---
title: Third
logsource: {product: p}
detection:
  sel: {x: a}
  condition: sel
""",
}


def _events():
    for x, y in itertools.product(["a", "z", "b", None, "missing"], repeat=2):
        event = {}
        if x != "missing":
            event["x"] = x
        if y != "missing":
            event["y"] = y
        yield event


def test_expansion_produces_pysigma_rule_counts():
    counts = {name: len(expand_collection(load_yaml_docs(text))) for name, text in COLLECTIONS.items()}
    assert counts == {"global-adds-selection": 1, "global-selection-member-condition": 1,
                      "global-narrows-to-dead": 1, "repeat-and-reset": 3}


def test_unknown_action_is_an_error(tmp_path):
    path = tmp_path / "bad.yml"
    path.write_text("action: merge\ntitle: x\n")
    [rule] = load_rules(str(path))
    assert not rule.ok and "collection action" in rule.error


@pytest.mark.parametrize("name", sorted(COLLECTIONS))
def test_collection_rules_agree_with_pysigma_sqlite_execution(name, tmp_path):
    collection = pytest.importorskip("sigma.collection")
    backend = pytest.importorskip("sigma.backends.sqlite").sqliteBackend
    text = COLLECTIONS[name]
    queries = backend().convert(collection.SigmaCollection.from_yaml(text))
    path = tmp_path / f"{name}.yml"
    path.write_text(text)
    rules = load_rules(str(path))
    assert len(rules) == len(queries) and all(rule.ok for rule in rules)
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE logs (id INTEGER, x TEXT, y TEXT)")
    events = list(_events())
    for i, event in enumerate(events):
        db.execute("INSERT INTO logs VALUES (?, ?, ?)", (i, event.get("x"), event.get("y")))
    for rule, query in zip(rules, queries):
        deployed = {row[0] for row in db.execute(query.replace("SELECT *", "SELECT id", 1))}
        ours = {i for i, event in enumerate(events) if matcher.evaluate(rule.doc, event)}
        assert ours == deployed, (name, rule.title, query)
        verdict = analyses.check(rule)["rule_satisfiable"]["status"]
        assert verdict == ("SAT" if deployed else "UNSAT"), (name, rule.title)


def test_single_documents_are_unchanged():
    doc = {"title": "t", "logsource": {"product": "p"}, "detection": {"s": {"x": "a"}, "condition": "s"}}
    assert expand_collection([doc]) == [doc]
    assert compile_rule(doc).ok
