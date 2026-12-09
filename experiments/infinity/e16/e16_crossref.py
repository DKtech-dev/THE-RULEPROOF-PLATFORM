"""E16: cross-reference E15's sufficient single modifiers with E9's per-cell Windows results.

Usage: python3 e16_crossref.py E15_UNITS_JSONL E9_ANALYSIS_JSON E9_POSTHOC_JSON|- OUT_JSON
Writes aggregates only (R39): counts of units and rules per category.
"""
import json
import sys
from collections import defaultdict


def main(e15_path, e9_path, posthoc_path, out_path):
    units = [json.loads(line) for line in open(e15_path, encoding="utf-8") if line.strip()]
    units = [u for u in units if u["key"][4] == "trimmed" and u["full"] == "EVADABLE"]
    cells = json.load(open(e9_path, encoding="utf-8"))["per_tool_modifier"]

    def strict_ok(tool, mod):
        c = cells.get(f"{tool}::{mod}")
        if c is None or c["n"] == 0:
            return None
        return c["non_equivalent"] == 0

    def loose_ok(tool, mod):
        c = cells.get(f"{tool}::{mod}")
        if c is None or c["n"] == 0:
            return None
        echo = sum(v for k, v in c["non_equiv_by_category"].items() if k in ECHO.get(f"{tool}::{mod}", {}))
        return c["non_equivalent"] - echo == 0

    ECHO = {}
    if posthoc_path != "-":
        ECHO = json.load(open(posthoc_path, encoding="utf-8"))

    cat_units = defaultdict(int)
    cat_rules = defaultdict(set)
    d_all = defaultdict(int)
    for u in units:
        rule, tool = u["key"][0], u["key"][2]
        s = u["sufficient"]
        if not s:
            cat = "D"
            d_all[{None: "untested", True: "all-cell equivalent", False: "all-cell non-equivalent"}[strict_ok(tool, "all")]] += 1
        else:
            st = [strict_ok(tool, m) for m in s]
            if any(x is True for x in st):
                cat = "A"
            elif all(x is None for x in st):
                cat = "B"
            else:
                cat = "C"
        cat_units[cat] += 1
        cat_rules[cat].add(rule)
    out = {
        "experiment": "E16",
        "population": len(units),
        "rules": len({u["key"][0] for u in units}),
        "units_per_category": dict(sorted(cat_units.items())),
        "rules_per_category": {k: len(v) for k, v in sorted(cat_rules.items())},
        "D_by_all_cell": dict(d_all),
        "e9_source": e9_path.split("/")[-2] if "/" in e9_path else e9_path,
    }
    json.dump(out, open(out_path, "w", encoding="utf-8"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:5])
