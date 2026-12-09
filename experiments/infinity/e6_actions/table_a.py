#!/usr/bin/env python3
"""E6 (a) table from the merged E6-A2 records (written 2026-12-07 after the run completed; it
applies the registered measure (a) and adds no new measure).

Units: (rule, tool, profile, domain) of the v3 E0 records. For each detector B0 (the v3 record),
B1, B2, B3, and H (OMEGA's hardened rule), the verdict per unit:
  - B1/B2/B3 'decided': the runner's verdict; 'unchanged (identical to B0)': B0's verdict;
    'transform error': ERROR.
  - UNDETERMINED is split by reason: refinement exhausted vs memory (resource-limited).
  - H: OMEGA's P3 status for the hardened rule: proved / refuted / no hardening produced.
    P3 (every τ⁺ obfuscation of a command the original rule detects is detected by H) is NOT
    the same property as a ROBUST verdict of H's own language; the two rows are reported side
    by side, never merged.
Strata (L29): rules with / without a CommandLine atom.

  python table_a.py --merged merged.jsonl --v3 V3_RECORDS --rules DIR [--json out.json]
"""
import argparse, collections, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from stratify_l29 import has_cmdline_atom  # noqa: E402


def v(p):
    if not p:
        return "MISSING"
    x = p.get("verdict")
    if x == "UNDETERMINED":
        return "UNDET_memory" if "memory" in str(p.get("reason", "")) else "UNDET_refinement"
    return x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--merged", required=True); ap.add_argument("--v3", required=True)
    ap.add_argument("--rules", required=True); ap.add_argument("--json")
    a = ap.parse_args()
    v3, cl, p3 = {}, {}, {}
    for l in open(a.v3, encoding="utf-8"):
        r = json.loads(l); k = (r["rule"], r["title"], r["tool"])
        v3[k] = r; cl.setdefault(r["rule"], has_cmdline_atom(os.path.join(a.rules, r["rule"])))
        p3[k] = (r.get("hardening") or {}).get("p3")
    det = collections.defaultdict(dict)
    for l in open(a.merged, encoding="utf-8"):
        r = json.loads(l); det[r["detector"]][(r["rule"], r["title"], r["tool"])] = r
    tab = collections.Counter(); rules_robust = collections.defaultdict(set)
    for k, r0 in v3.items():
        st = "cmdline" if cl[k[0]] else "no_cmdline"
        for pr in r0.get("profiles", []):
            for dom in ("trimmed", "all"):
                verd = {"B0": v(pr.get(dom))}
                for d in ("B1", "B2", "B3"):
                    rd = det[d].get(k)
                    if rd is None:
                        verd[d] = "MISSING"
                    elif rd.get("status") == "decided":
                        q = next((x for x in rd.get("profiles", []) if x["profile"] == pr["profile"]), None)
                        verd[d] = v(q.get(dom) if q else None)
                    elif str(rd.get("status", "")).startswith("unchanged"):
                        verd[d] = verd["B0"]
                    else:
                        verd[d] = "ERROR"
                verd["H"] = {True: "P3 proved", False: "P3 refuted"}.get(p3[k], "no hardening produced")
                for d, x in verd.items():
                    tab[(st, dom, d, x)] += 1
                    if x.startswith("ROBUST") or x == "P3 proved":
                        rules_robust[(st, dom, d)].add(k[0])
    out = {}
    for (st, dom, d, x), n in sorted(tab.items()):
        out.setdefault(f"{st}|{dom}", {}).setdefault(d, {})[x] = n
    for key in out:
        st, dom = key.split("|")
        for d in out[key]:
            out[key][d]["rules_with_a_ROBUST_or_P3_unit"] = len(rules_robust[(st, dom, d)])
    if a.json:
        json.dump(out, open(a.json, "w", encoding="utf-8"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
