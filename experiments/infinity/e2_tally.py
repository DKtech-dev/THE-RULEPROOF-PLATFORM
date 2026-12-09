#!/usr/bin/env python3
"""E2 (v3): tallies of the merged record set (merge_e2_shards.py output).

Unit classes use the pre-registered `unit_class` of e2v4_actions/analyse.py (CERTIFIED with
ALREADY_ROBUST / REPAIRED, NO_FEASIBLE_GROUP, RESOURCE_LIMITED, OTHER_ERROR, NOT_RUN). Reported:
- unit classes, overall and by shard; the certified-within-budget share with its upper bound
  (certified + resource-limited), per the censoring clarification;
- group outcomes;
- H4 (hardened ⊇ least) and H5 (hardened = least) per VERIFIED group, split by OMEGA's P3 claim
  for the (rule, tool) pair in the v3 records (`hardening.p3`);
- E3 closure (`least_closed`) per VERIFIED group;
- rules with a certified unit (clustering).
Aggregates only.

  python e2_tally.py --merged merged.jsonl --v3-records universal_records.jsonl [--json out.json]
"""
import argparse, collections, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "e2v4_actions"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
sys.path.insert(0, HERE)
from analyse import unit_class  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--merged", required=True)
    ap.add_argument("--v3-records", required=True)
    ap.add_argument("--json")
    a = ap.parse_args()
    p3 = {}
    for l in open(a.v3_records, encoding="utf-8"):
        r = json.loads(l)
        p3[(r["rule"], r.get("title"), r["tool"])] = (r.get("hardening") or {}).get("p3")
    recs = [json.loads(l) for l in open(a.merged, encoding="utf-8")]
    cls, sub, by_shard = collections.Counter(), collections.Counter(), collections.Counter()
    grp, h4, h5, e3 = (collections.Counter() for _ in range(4))
    unit_h4 = collections.Counter()
    rules_cert, rules_all = set(), set()
    for r in recs:
        rule, title, tool = r["key"][0], r["key"][1], r["key"][2]
        c, s = unit_class(r)
        cls[c] += 1
        by_shard[f"{r.get('shard', 'A')}|{c}"] += 1
        rules_all.add(rule)
        claim = p3.get((rule, title, tool), "missing")
        if c == "CERTIFIED":
            sub[s] += 1
            rules_cert.add(rule)
        vs = []
        for g in r.get("groups") or []:
            grp[g.get("outcome")] += 1
            if g.get("outcome") == "VERIFIED least":
                h4[f"omega_p3={claim}|{g.get('hardened_contains_least')}"] += 1
                h5[f"omega_p3={claim}|{g.get('hardened_equals_least')}"] += 1
                e3[str(g.get("least_closed"))] += 1
                vs.append(g.get("hardened_contains_least"))
        if c == "CERTIFIED" and s == "REPAIRED":
            unit_h4[f"omega_p3={claim}|" + ("all_true" if vs and all(x is True for x in vs) else
                                             "some_false" if any(x is False for x in vs) else "not_compared")] += 1
    n = len(recs)
    out = {"units": n, "rules": len(rules_all), "unit_class": dict(cls), "certified_sub": dict(sub),
           "certified_share": cls["CERTIFIED"] / n,
           "certified_share_upper": (cls["CERTIFIED"] + cls["RESOURCE_LIMITED"]) / n,
           "rules_with_certified_unit": len(rules_cert), "by_shard": dict(sorted(by_shard.items())),
           "group_outcomes": dict(grp), "H4_groups": dict(sorted(h4.items())), "H5_groups": dict(sorted(h5.items())),
           "H4_units_REPAIRED": dict(sorted(unit_h4.items())), "E3_least_closed_groups": dict(e3)}
    print(json.dumps(out, indent=1))
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
