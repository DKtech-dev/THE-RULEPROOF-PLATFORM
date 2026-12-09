#!/usr/bin/env python3
"""L29 stratification of universal-decision verdicts: rules with and without a CommandLine atom.

A rule "has a CommandLine atom" if any field key in its `detection` section, other than
`condition`, names the CommandLine field (`CommandLine`, `CommandLine|contains`, ...), or if a
selection is a keyword list (a bare list or string, which Sigma matches against every field,
the command line included). Every other rule constrains only fields that command-line
rewriting cannot change, so its command-line language is Sigma* for every assignment and
ROBUST holds trivially.

Input: one or more universal_records.jsonl files (exp_universal.py format). Output: per file,
the profile-level verdict table per domain and stratum, and the rule counts per stratum.
Aggregates only; no rule names are printed.

  python stratify_l29.py --rules RULE_DIR --records a.jsonl [b.jsonl ...] [--json out.json]
"""
import argparse
import collections
import json
import os

import yaml

VERDICTS = ("ROBUST", "EVADABLE", "UNDETERMINED", "TIMEOUT", "ERROR")


def has_cmdline_atom(rule_path):
    with open(rule_path, encoding="utf-8") as f:
        docs = [d for d in yaml.safe_load_all(f) if isinstance(d, dict)]
    for d in docs:
        det = d.get("detection") or {}
        for name, sel in det.items():
            if name == "condition":
                continue
            if isinstance(sel, (str, int)) or (isinstance(sel, list) and sel
                                               and not all(isinstance(x, dict) for x in sel)):
                return True                       # keyword selection: matches any field
            maps = sel if isinstance(sel, list) else [sel]
            for m in maps:
                if isinstance(m, dict) and any(str(k).split("|")[0] == "CommandLine" for k in m):
                    return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", required=True)
    ap.add_argument("--records", nargs="+", required=True)
    ap.add_argument("--json")
    a = ap.parse_args()
    cache, out = {}, {}
    for path in a.records:
        table = collections.Counter()
        rules = {True: set(), False: set()}
        units = collections.Counter()
        for line in open(path, encoding="utf-8"):
            r = json.loads(line)
            fn = r["rule"]
            if fn not in cache:
                cache[fn] = has_cmdline_atom(os.path.join(a.rules, fn))
            s = cache[fn]
            rules[s].add(fn)
            for p in r.get("profiles", []):
                units[s] += 1
                for dom in ("trimmed", "all"):
                    v = (p.get(dom) or {}).get("verdict", "ERROR")
                    table[(dom, s, v if v in VERDICTS else "ERROR")] += 1
        res = {"rules_with_cmdline_atom": len(rules[True]), "rules_without": len(rules[False]),
               "units_with": units[True], "units_without": units[False], "tables": {}}
        for dom in ("trimmed", "all"):
            for s in (True, False):
                row = {v: table[(dom, s, v)] for v in VERDICTS}
                row["total"] = sum(row.values())
                res["tables"][f"{dom}|{'cmdline' if s else 'no_cmdline'}"] = row
        out[path] = res
    print(json.dumps(out, indent=1))
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
