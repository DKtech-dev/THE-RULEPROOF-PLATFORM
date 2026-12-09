#!/usr/bin/env python3
"""E12: aggregate the shards of one conformance run and classify the misses.

Reads every `res_<set>_<j>.json` (model v3, check_membership.py) and `res4_<set>_<j>.json`
(model v4, check_v4.py) under RUN_DIR/shard-*/ and prints, per input set and model:
- the summed counters;
- outputs and misses per scenario class: `all` (UI order), `all_model_order` (out of scope,
  L30) and single modifiers, split by domain;
- the misses (as recorded, up to the checker's cap per file) classified by a first-pass cause:
  EXPANDING   the original contains a character whose JavaScript upper case is longer than
              one code unit (af.expanding());
  MODEL_ORDER scenario all_model_order;
  OTHER       anything else (to be root-caused by hand).
Distinct inputs and (tool, scenario) cells are counted for every class. The recorded misses
are capped per file (`--max-misses`); the counters are not. `files_at_cap` counts the files whose
recorded misses are fewer than their v3 over_ii misses, so the cause table is then a prefix sample.

  python aggregate.py RUN_DIR [--json out.json]
"""
import argparse
import collections
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "src"))
from ruleproof import argfuscator as af  # noqa: E402

EXP = af.expanding()                 # CharSet; supports `ch in EXP`


def scen_class(s):
    return "all" if s == "all" else ("all_model_order" if s == "all_model_order" else "single")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("--json")
    a = ap.parse_args()
    out = {}
    for model, prefix in (("v3", "res"), ("v4", "res4")):
        for path in sorted(glob.glob(os.path.join(a.run_dir, "shard-*", f"{prefix}_*.json"))):
            name = os.path.basename(path)[len(prefix) + 1:-5]          # <set>_<j>
            st = name.rsplit("_", 1)[0]
            d = json.load(open(path, encoding="utf-8"))
            key = f"{st}|{model}"
            o = out.setdefault(key, {"files": 0, "counts": collections.Counter(),
                                     "cells": collections.Counter(), "misses_recorded": 0,
                                     "files_at_cap": 0, "cause": collections.Counter(),
                                     "cause_inputs": collections.defaultdict(set),
                                     "cause_cells": collections.defaultdict(set),
                                     "other_examples": []})
            o["files"] += 1
            o["counts"].update(d.get("counts", {}))
            for k in ("inputs_tokenise_failed", "generator_errors", "outputs_read", "originals"):
                o["counts"][k] += d.get(k, 0)
            o["counts"]["n_failures"] += d.get("n_failures", 0)
            for cell, c in d.get("by_tool_scenario", {}).items():
                sc = scen_class(cell.split("::", 1)[1])
                for k, v in c.items():
                    o["cells"][f"{sc}|{k}"] += v
            ms = d.get("misses", [])
            o["misses_recorded"] += len(ms)
            if len(ms) < d.get("counts", {}).get("over_ii=False", 0):
                o["files_at_cap"] += 1                    # recorded misses are a capped prefix
            for m in ms:
                if m.get("result", {}).get("over_ii") is not False:
                    continue
                if m["scenario"] == "all_model_order":
                    c = "MODEL_ORDER"
                elif any(ch in EXP for ch in m["original"]):
                    c = "EXPANDING"
                else:
                    c = "OTHER"
                c = f"{m.get('domain', '?')}|{scen_class(m['scenario'])}|{c}"
                o["cause"][c] += 1
                o["cause_inputs"][c].add(m["id"])
                o["cause_cells"][c].add((m["tool"], m["scenario"]))
                if c.endswith("OTHER") and len(o["other_examples"]) < 40:
                    o["other_examples"].append({k: m[k] for k in ("id", "tool", "scenario", "original", "variant")})
    res = {}
    for key, o in sorted(out.items()):
        res[key] = {"files": o["files"], "counts": dict(o["counts"]), "cells": dict(o["cells"]),
                    "misses_recorded": o["misses_recorded"], "files_at_cap": o["files_at_cap"],
                    "cause": {c: {"outputs": n, "inputs": len(o["cause_inputs"][c]),
                                  "cells": len(o["cause_cells"][c])} for c, n in o["cause"].items()},
                    "other_examples": o["other_examples"]}
    if a.json:
        json.dump(res, open(a.json, "w", encoding="utf-8"), indent=1, ensure_ascii=True)   # lone surrogates occur
    for key, r in res.items():
        print("==", key, "files", r["files"], "misses recorded", r["misses_recorded"], "files at cap", r["files_at_cap"])
        c = r["counts"]
        print("  outputs", c.get("outputs"), "gen errors", c.get("generator_errors"), "tokenise failed",
              c.get("inputs_tokenise_failed"), "unchecked", c.get("unchecked", 0), "failures", c.get("n_failures"))
        print("  in_domain over_ii True/False", c.get("in_domain:over_ii=True", 0), c.get("in_domain:over_ii=False", 0),
              "| out_of_domain", c.get("out_of_domain:over_ii=True", 0), c.get("out_of_domain:over_ii=False", 0))
        for sc in ("all", "single", "all_model_order"):
            print(f"  cells {sc}: over_ii True {r['cells'].get(sc + '|over_ii=True', 0)} False {r['cells'].get(sc + '|over_ii=False', 0)}"
                  f" | in_domain True {r['cells'].get(sc + '|in_domain:over_ii=True', '-')} False {r['cells'].get(sc + '|in_domain:over_ii=False', '-')}"
                  f" (domain split per cell exists from amendment A3 on; '-' = not recorded)")
        for cause, v in sorted(r["cause"].items()):
            print("   ", cause, v)


if __name__ == "__main__":
    main()
