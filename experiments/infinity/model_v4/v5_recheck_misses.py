#!/usr/bin/env python3
"""V5 check 1 (registry V5): re-check recorded in-scope, in-D4 v4 misses of E12 under v5.

Reads the `misses` of check_v4 result files (res4_*.json, or a local re-check of regenerated
outputs) and keeps those with domain in_domain, a scenario other than all_model_order (L30)
and over_ii False. For each, it reports v4 over_ii and v5 over_ii / over_i / exact. The
profile is found from the tool. A tool with more than one profile is tried on each, and the
miss counts as covered if some profile's v5 accepts it, with the profile reported. Aggregates
and, for misses v5 does not cover, the record, are printed.

  python v5_recheck_misses.py --models MODELS FILE...
"""
import argparse, collections, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import model_v4 as m4  # noqa: E402
import model_v5 as m5  # noqa: E402
from ruleproof import sfa, argfuscator as af  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True)
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()
    models = af.load_models(a.models)
    seen, rows = set(), []
    for p in a.files:
        for m in json.load(open(p, encoding="utf-8")).get("misses", []):
            if m.get("domain") != "in_domain" or m["scenario"] == "all_model_order" or m["result"].get("over_ii"):
                continue
            k = (m["tool"], m["input"], m["variant"])
            if k in seen:
                continue
            seen.add(k)
            rows.append(m)
    C = collections.Counter()
    for m in rows:
        res = []
        for prof in models.get(m["tool"], []):
            if not prof.modelled():
                continue
            v4 = bool(m4.GlobalModelV4.of(prof, None).image(sfa.literal(m["original"])).accepts(m["variant"]))
            ii = bool(m5.GlobalModelV5.of(prof, None).image(sfa.literal(m["original"])).accepts(m["variant"]))
            i = bool(m5.GlobalModelV5.of(prof, m["tool"]).image(sfa.literal(m["original"])).accepts(m["variant"]))
            ex = m5.generates5(prof, m["input"], m["variant"])
            res.append((prof.index, m5.shifty(prof), v4, ii, i, ex))
        cov = [r for r in res if r[3] and r[4] and r[5]]
        C[("covered" if cov else "NOT_COVERED", m["tool"], m["scenario"])] += 1
        print(json.dumps({"tool": m["tool"], "scenario": m["scenario"], "id": m["id"],
                          "profiles": [dict(zip(("index", "shifty", "v4_over_ii", "v5_over_ii", "v5_over_i", "v5_exact"), r)) for r in res],
                          **({} if cov else {"input": m["input"], "variant": m["variant"]})}, ensure_ascii=False))
    print("distinct in-scope in-D4 v4 misses", len(rows))
    for k, v in sorted(C.items()):
        print(" ", k, v)


if __name__ == "__main__":
    main()
