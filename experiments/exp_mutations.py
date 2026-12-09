"""E12: metamorphic testing of semantic diff on real rules.

Each mutation of a real SigmaHQ rule has an expected direction that follows from Sigma's
semantics alone, without RuleProof:

  add-value      add a fresh value to an OR value list of a positive selection   EQUIVALENT | BROADENED
  remove-value   remove one value from an OR value list (two or more values)     EQUIVALENT | NARROWED
  add-item       add a fresh field condition to a positive selection map         EQUIVALENT | NARROWED
  reorder        reverse every value list and map                                EQUIVALENT
  rename         rename a search identifier consistently in the condition       EQUIVALENT
  duplicate      repeat a value inside its list                                  EQUIVALENT

A selection is positive when no path from the condition root to it passes through `not`, and
its key carries no `all` modifier (under `all` a value list is a conjunction). Adding or
removing values under a negated selection reverses the direction, so such selections are not
mutated. A verdict outside the expected set is a metamorphic violation; UNDETERMINED is counted
separately.

Usage: exp_mutations.py <rules_dir> <out.json> [--rules 600 --seed 12]
"""
import argparse
import copy
import glob
import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from ruleproof import analyses, clear_caches  # noqa: E402
from ruleproof.limits import WallTimeout, wall_limit  # noqa: E402
from ruleproof.sigma import compile_rule, load_rules, parse_condition, resolve_of  # noqa: E402

EXPECTED = {"add-value": {"EQUIVALENT", "BROADENED"}, "remove-value": {"EQUIVALENT", "NARROWED"},
            "add-item": {"EQUIVALENT", "NARROWED"}, "reorder": {"EQUIVALENT"}, "rename": {"EQUIVALENT"},
            "duplicate": {"EQUIVALENT"}}
FRESH = "ruleproof-mutation-7f3a"


def positive_selections(det):
    ids = [k for k in det if k != "condition"]
    conds = det["condition"] if isinstance(det["condition"], list) else [det["condition"]]
    polarity = {}

    def walk(node, negated):
        kind = node[0]
        if kind == "id":
            polarity.setdefault(node[1], set()).add(negated)
        elif kind == "not":
            walk(node[1], not negated)
        elif kind in ("and", "or"):
            for child in node[1]:
                walk(child, negated)
        elif kind == "of":
            for name in resolve_of(node[2], ids):
                polarity.setdefault(name, set()).add(negated)

    for cond in conds:
        walk(parse_condition(cond), False)
    return [name for name, signs in polarity.items() if signs == {False}]


def _maps(selection):
    if isinstance(selection, dict):
        return [selection]
    if isinstance(selection, list):
        return [item for item in selection if isinstance(item, dict)]
    return []


def mutate(doc, op, r):
    new = copy.deepcopy(doc)
    det = new["detection"]
    if op == "reorder":
        def rev(x):
            if isinstance(x, dict):
                return {k: rev(v) for k, v in reversed(list(x.items()))}
            if isinstance(x, list):
                return [rev(v) for v in reversed(x)]
            return x
        cond = det["condition"]
        new["detection"] = dict(rev({k: v for k, v in det.items() if k != "condition"}), condition=cond)
        return new
    if op == "rename":
        names = [k for k in det if k != "condition" and isinstance(det["condition"], str)]
        if not names:
            return None
        name = r.choice(names)
        import re
        if not re.search(rf"(?<![\w*]){re.escape(name)}(?![\w*])", det["condition"]) or "*" in det["condition"] \
                or " them" in det["condition"]:
            return None
        det[name + "_renamed"] = det.pop(name)
        det["condition"] = re.sub(rf"(?<![\w*]){re.escape(name)}(?![\w*])", name + "_renamed", det.pop("condition"))
        det["condition"] = det["condition"]
        return new
    positive = positive_selections(det)
    candidates = []
    for name in positive:
        for mapping in _maps(det.get(name)):
            for key, value in mapping.items():
                mods = [m.lower() for m in key.split("|")[1:]]
                if "all" in mods or any(m in mods for m in ("re", "cidr", "gt", "gte", "lt", "lte", "exists")):
                    continue
                candidates.append((mapping, key, value))
    if not candidates:
        return None
    mapping, key, value = r.choice(candidates)
    values = value if isinstance(value, list) else [value]
    if any(not isinstance(v, str) for v in values):
        return None
    if op == "add-value":
        mapping[key] = values + [FRESH]
    elif op == "remove-value":
        if len(values) < 2:
            return None
        mapping[key] = values[1:]
    elif op == "duplicate":
        mapping[key] = values + [values[0]]
    elif op == "add-item":
        mapping[FRESH + "Field"] = FRESH
    return new


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rules")
    ap.add_argument("out")
    ap.add_argument("--rules-count", type=int, default=600)
    ap.add_argument("--seed", type=int, default=12)
    ap.add_argument("--rule-seconds", type=float, default=5.0)
    args = ap.parse_args()
    r = random.Random(args.seed)
    paths = sorted(glob.glob(os.path.join(args.rules, "**", "*.yml"), recursive=True))
    rules = [rule for rule in (x for p in paths for x in load_rules(p)) if rule.ok]
    sample = r.sample(rules, min(args.rules_count, len(rules)))
    rows, start = [], time.time()
    for rule in sample:
        for op in EXPECTED:
            mutated = mutate(rule.doc, op, r)
            if mutated is None:
                continue
            clear_caches()
            other = compile_rule(mutated, rule.path)
            try:
                with wall_limit(args.rule_seconds) as deadline:
                    verdict = analyses.diff(rule, other, {"deadline": deadline})["verdict"]
            except WallTimeout:
                verdict = "UNDETERMINED"
            ok = verdict in EXPECTED[op] or verdict == "UNDETERMINED"
            rows.append({"path": rule.path, "op": op, "verdict": verdict, "expected": sorted(EXPECTED[op]),
                         "violation": not ok})
    summary = {}
    for op in EXPECTED:
        mine = [x for x in rows if x["op"] == op]
        summary[op] = {"mutations": len(mine), "violations": sum(x["violation"] for x in mine),
                       "undetermined": sum(x["verdict"] == "UNDETERMINED" for x in mine),
                       "verdicts": {v: sum(x["verdict"] == v for x in mine) for v in sorted({x["verdict"] for x in mine})}}
    out = {"rules_sampled": len(sample), "seed": args.seed, "seconds": round(time.time() - start, 1),
           "summary": summary, "violations": [x for x in rows if x["violation"]], "rows": rows}
    with open(args.out, "w") as stream:
        json.dump(out, stream, indent=1)
    print(json.dumps({k: v for k, v in out.items() if k not in ("rows",)}, indent=1))


if __name__ == "__main__":
    main()
