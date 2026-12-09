#!/usr/bin/env python3
"""E12-O amendment A1 analysis, written 2026-12-07 before any A1 outcome.

Input: decrypted shards (actions_decrypt_all.sh) holding order_records_part*.jsonl, and A's
private v3 and V4-R records, which define the 53 E12-O units:
  scope (i):  v3 ROBUST (rule, tool, profile, domain) units whose rule has a CommandLine atom;
  scope (ii): V4-R STILL_ROBUST units whose rule has a CommandLine atom.
Runner records outside these units are reported apart, never counted.
Per scope and domain: ORDER_FREE, ORDER_FREE_PERM, ORDER_DEPENDENT, UNDECIDED (with the phase
reached), NOT_STARTED, NOT_ROBUST_ON_RERUN (the v4 decision on the runner was not ROBUST:
examined by hand), MISSING (no runner record).
Claim rule (registry): ORDER_FREE and ORDER_FREE_PERM are robust for every order the UI allows
(ORDER_FREE also for repetitions); all others stay "UI default order only".

  python analyse.py DECRYPTED_RUN_DIR --v3 V3 --v4r V4R --rules DIR [--json out.json]
"""
import argparse, collections, glob, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from stratify_l29 import has_cmdline_atom  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run"); ap.add_argument("--v3", required=True); ap.add_argument("--v4r", required=True)
    ap.add_argument("--rules", required=True); ap.add_argument("--json")
    a = ap.parse_args()
    cl, want = {}, {}
    for l in open(a.v3, encoding="utf-8"):
        r = json.loads(l)
        cl.setdefault(r["rule"], has_cmdline_atom(os.path.join(a.rules, r["rule"])))
        if cl[r["rule"]]:
            for p in r.get("profiles", []):
                for d in ("trimmed", "all"):
                    if (p.get(d) or {}).get("verdict") == "ROBUST":
                        want[("i", json.dumps([r["rule"], r["title"], r["tool"], int(p["profile"]), d]))] = 1
    for l in open(a.v4r, encoding="utf-8"):
        r = json.loads(l); k = r["key"]
        if r.get("outcome") == "STILL_ROBUST" and cl.setdefault(k[0], has_cmdline_atom(os.path.join(a.rules, k[0]))):
            want[("ii", json.dumps([k[0], k[1], k[2], int(k[3]), k[4]]))] = 1
    got, dup = {}, 0
    for f in glob.glob(os.path.join(a.run, "shard-*", "order_records_part*.jsonl")):
        for l in open(f, encoding="utf-8"):
            r = json.loads(l); k = (r["scope"], json.dumps(r["key"]))
            dup += k in got; got[k] = r
    tab = collections.Counter(); phases = collections.Counter(); stages = collections.Counter()
    for k in want:
        r = got.get(k); dom = json.loads(k[1])[4]
        if r is None:
            o = "MISSING"
        elif r["outcome"] == "NOT_ROBUST":
            o = "NOT_ROBUST_ON_RERUN"
        else:
            o = r["outcome"]
            for t in r.get("terms", []):
                if t["outcome"] in ("UNDECIDED", "NOT_STARTED"):
                    ph = t.get("phase") or {}
                    phases[f"{ph.get('step')}|round {ph.get('closure_round')}|perms {ph.get('permutations_checked')}"] += 1
                stages[len(t.get("stages", []))] += 1
        tab[f"{k[0]}|{dom}|{o}"] += 1
    out = {"e12o_units": len(want), "runner_records": len(got), "duplicates": dup,
           "runner_records_outside_units": len(set(got) - set(want)),
           "outside_units_verdicts": dict(collections.Counter(f"{k[0]}|{got[k].get('verdict')}" for k in set(got) - set(want))),
           "table": dict(sorted(tab.items())), "undecided_phase": dict(phases),
           "robust_for_all_ui_orders": sum(v for k, v in tab.items() if k.endswith(("ORDER_FREE", "ORDER_FREE_PERM")))}
    if a.json:
        json.dump(out, open(a.json, "w", encoding="utf-8"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
