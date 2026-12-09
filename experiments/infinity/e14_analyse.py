#!/usr/bin/env python3
"""E14 (registry): the cost of deployability, hardened rule H against least repair rho.

Primary measures, from the E2-v4 A2 records (census groups with H recomputed on A's host):
  1. share of groups with hardened_equals_least, among VERIFIED groups with
     hardened_contains_least true;
  2. distribution of avoidable_expansion_len for the others;
  R-v4-1 profiles (L32) reported apart.
  3. (manual) the avoidable-expansion examples are written to --examples (private) for the
     classification by mechanism; only counts are published.
OpTC pairing (E6-A1, v3 groups, labelled v3): per (rule, tool) with both H and R evaluated,
events H flags that no R profile of that (rule, tool) flags.

  e14_analyse.py --h4 A2_RECORDS.jsonl --e6-ckpt detectors_checkpoint.jsonl \
      --rho-dir out/e6a1_rho3 --examples PRIVATE.jsonl
"""
import argparse
import glob
import json
import os
import statistics
from collections import Counter, defaultdict

R_V4_1 = {("makecab", 0), ("adfind", 0), ("extrac32", 0), ("expand", 1)}


def census(path, examples_path):
    groups = Counter()
    lens = defaultdict(list)
    ex = []
    with open(path, encoding="utf-8") as fh:
        recs = [json.loads(line) for line in fh]
    for r in recs:
        if r.get("error"):
            continue
        tool, prof = r["key"][2], r["key"][3]
        part = "R-v4-1" if (tool, prof) in R_V4_1 else "main"
        for gi, g in enumerate(r.get("groups") or []):
            if g.get("outcome") != "VERIFIED least" or g.get("hardened_contains_least") is not True:
                continue
            groups[(part, "equals" if g["hardened_equals_least"] else "strictly larger")] += 1
            if not g["hardened_equals_least"]:
                n = g.get("avoidable_expansion_len")
                lens[part].append(n)
                ex.append({"key": r["key"], "group": gi, "len": n,
                           "example": g.get("avoidable_expansion_example")})
    with open(examples_path, "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in ex)
    out = {"groups": {f"{a}/{b}": v for (a, b), v in sorted(groups.items())}}
    for part, ls in lens.items():
        known = [x for x in ls if x is not None]
        out[f"avoidable_expansion_len/{part}"] = {
            "n": len(ls), "missing": len(ls) - len(known),
            "min": min(known, default=None), "median": statistics.median(known) if known else None,
            "max": max(known, default=None),
            "histogram": dict(sorted(Counter(
                "1-4" if x <= 4 else "5-8" if x <= 8 else "9-16" if x <= 16 else "17-32" if x <= 32
                else ">32" for x in known).items()))}
    return out


def optc(ckpt, rho_dir):
    res = {}
    with open(ckpt, encoding="utf-8") as fh:
        fh.readline()
        for line in fh:
            d = json.loads(line)
            res[tuple(d["fk"])] = set(d["matched"])
    rho = defaultdict(set)
    rho_units = defaultdict(int)
    for f in glob.glob(os.path.join(rho_dir, "rho_part*of*.jsonl")):
        with open(f, encoding="utf-8") as fh:
            ds = [json.loads(line) for line in fh]
        for d in ds:
            u = d["unit"]
            rho[(u[0] + "|" + u[1], u[2])] |= set(d["matched"])
            rho_units[(u[0] + "|" + u[1], u[2])] += 1
    paired = [k for k in res if k[0] == "H" and (k[1], k[2]) in rho]
    excess = sum(len(res[k] - rho[(k[1], k[2])]) for k in paired)
    rho_excess = sum(len(rho[(k[1], k[2])] - res[k]) for k in paired)
    return {"label": "v3 groups (E2 v3 least repairs, E6-A1)",
            "rule_tool_pairs_with_H_and_rho": len(paired),
            "pairs_with_H_fp": sum(bool(res[k]) for k in paired),
            "H_fp_events_not_raised_by_rho": excess,
            "rho_fp_events_not_raised_by_H": rho_excess,
            "H_units_without_rho": sum(1 for k in res if k[0] == "H" and (k[1], k[2]) not in rho)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--h4", required=True)
    ap.add_argument("--e6-ckpt", required=True)
    ap.add_argument("--rho-dir", required=True)
    ap.add_argument("--examples", required=True)
    a = ap.parse_args()
    print(json.dumps({"census": census(a.h4, a.examples), "optc": optc(a.e6_ckpt, a.rho_dir)},
                     indent=1))


if __name__ == "__main__":
    main()
