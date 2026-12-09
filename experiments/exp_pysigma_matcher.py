"""E9: compare RuleProof's independent matcher with SigmaHQ's own matcher (pySigma sigma.matching).

Two event sets per rule: the solver-generated boundary events of the SQLite cross-check
(witnesses, non-matches, exclusion and identifier events, case mutations), and, where SigmaHQ
recorded them, the rule's regression events. An event counts as compared when RuleProof's matcher
decides it (True or False) and pySigma evaluates it without raising.
Usage: exp_pysigma_matcher.py <sigma_repo> <out.json> [--workers N]
"""
import argparse
import glob
import importlib.util
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import yaml  # noqa: E402

from ruleproof import clear_caches, matcher  # noqa: E402
from ruleproof.limits import WallTimeout, wall_limit  # noqa: E402
from ruleproof.sigma import load_rules  # noqa: E402
from ruleproof.xcheck import witnesses  # noqa: E402

_spec = importlib.util.spec_from_file_location("e2", os.path.join(HERE, "exp_regression_events.py"))
E2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(E2)
REGRESSION = {}


def _init(repo):
    for info in glob.glob(os.path.join(repo, "regression_data", "**", "info.yml"), recursive=True):
        meta = yaml.safe_load(open(info))
        rid = ((meta.get("rule_metadata") or [{}])[0]).get("id")
        path = os.path.join(os.path.dirname(info), f"{rid}.json")
        if rid and os.path.exists(path):
            REGRESSION[rid] = path


def one(path):
    from sigma.collection import SigmaCollection
    from sigma.matching import Event, EventLogSource, SigmaRuleMatcher
    from sigma.matching.compiler import MatchCompiler
    rows = []
    text = open(path, encoding="utf-8").read()
    try:
        theirs = SigmaCollection.from_yaml(text).rules
    except Exception as exc:  # noqa: BLE001
        return [{"path": path, "skip": f"pySigma parse: {type(exc).__name__}"}]
    ours = load_rules(path)
    if len(theirs) != len(ours):
        return [{"path": path, "skip": "document count differs"}]
    compiler = MatchCompiler()
    for rule, sigma_rule in zip(ours, theirs):
        clear_caches()
        row = {"path": path, "title": rule.title}
        rows.append(row)
        if not rule.ok:
            row["skip"] = "ruleproof compile error"
            continue
        try:
            pymatch = SigmaRuleMatcher(sigma_rule, compiler)
        except Exception as exc:  # noqa: BLE001
            row["skip"] = f"pySigma compile: {type(exc).__name__}: {str(exc)[:80]}"
            continue
        sets = {}
        try:
            with wall_limit(20) as deadline:
                sets["boundary"] = [e for _, e in witnesses(rule, deadline)[0]]
        except WallTimeout:
            sets["boundary"] = []
        if rule.rid in REGRESSION:
            sets["regression"] = [E2.flatten(e) for e in E2.read_events(REGRESSION[rule.rid])]
        ls = rule.logsource if isinstance(rule.logsource, dict) else {}
        source = EventLogSource(ls.get("category"), ls.get("product"), ls.get("service"))
        for name, events in sets.items():
            compared = disagree = errors = 0
            examples = []
            for event in events:
                mine = matcher.evaluate(rule.doc, event)
                if mine is None:
                    continue
                try:
                    data = {k: v for k, v in event.items() if v is not None}
                    hit = pymatch.matches(Event(datetime.now(timezone.utc), source, data)) is not None
                except Exception:  # noqa: BLE001
                    errors += 1
                    continue
                compared += 1
                if hit != mine:
                    disagree += 1
                    if len(examples) < 2:
                        examples.append({"event": event, "ruleproof": mine, "pysigma": hit})
            row[name] = {"compared": compared, "disagreements": disagree, "pysigma_errors": errors, "examples": examples}
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo"); ap.add_argument("out"); ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    files = sorted(glob.glob(os.path.join(a.repo, "rules", "**", "*.yml"), recursive=True))
    started = time.perf_counter()
    with ProcessPoolExecutor(a.workers, initializer=_init, initargs=(a.repo,)) as ex:
        rows = [r for chunk in ex.map(one, files, chunksize=8) for r in chunk]
    summary = {"rules": len(rows), "skipped": dict(Counter(r["skip"].split(":")[0] for r in rows if "skip" in r))}
    for name in ("boundary", "regression"):
        tested = [r for r in rows if name in r and r[name]["compared"]]
        summary[name] = {"rules_compared": len(tested), "events_compared": sum(r[name]["compared"] for r in tested),
                         "rules_with_disagreement": sum(r[name]["disagreements"] > 0 for r in tested),
                         "events_disagreeing": sum(r[name]["disagreements"] for r in tested),
                         "pysigma_errors": sum(r[name]["pysigma_errors"] for r in rows if name in r)}
    summary["wall_seconds"] = time.perf_counter() - started
    json.dump({"summary": summary, "rows": rows}, open(a.out, "w"), indent=1, default=str)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
