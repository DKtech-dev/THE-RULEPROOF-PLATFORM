#!/usr/bin/env python3
"""E2-v4 (registry) analysis, written 2026-12-07 before any E2-v4 outcome.

Input: the decrypted shards of one run (actions_decrypt_all.sh), each with
e0_universal_records.jsonl, least_records_part{0,1}.jsonl and env.txt.

The plan is rebuilt exactly as exp_certify_v4_census.plan_census builds it: every trimmed
(rule, tool, profile) unit of the shard's E0 records whose rule has a CommandLine atom.
Unit classes (the estimand is "certified within the registered budget"; registry note
"Censoring and estimands"):
  CERTIFIED          every group VERIFIED least or INFEASIBLE, at least one VERIFIED least;
                     split into ALREADY_ROBUST (every verified group already robust for τ⁺)
                     and REPAIRED;
  NO_FEASIBLE_GROUP  every group INFEASIBLE (reported apart, not certified);
  RESOURCE_LIMITED   timeout, MemoryError, or a checker out-of-memory / killed exit;
  OTHER_ERROR        any other error (listed, root-caused by hand);
  NOT_RUN            planned, no record (the runner's 320-min census budget ran out).
Denominator: every planned unit. Reported: certified share, the reachable bound
(certified + resource-limited + not run), detection preservation of the hardened rule
(hardened_contains_least over the verified groups of REPAIRED units), and the censoring profile
(tool, modelled-modifier count and E0 seconds for certified against censored units).
Also, as registered:
  - attempted share (units with any record / planned); the census is primary if >= 90%;
  - H4 split by OMEGA's own P3 claim for the hardened rule (registry E2, attempt 2);
  - the units of the four R-v4-1 profiles (L32) are counted but excluded from the claim
    figures (`claim_*` keys);
  - with --v3-records, the runner's E0 verdicts against A's v3 records (agreement per unit and
    trimmed domain; TIMEOUT and ERROR kept apart), as for E0-R (a).

  python analyse.py DECRYPTED_RUN_DIR --rules SIGMA_PROCESS_CREATION_DIR [--json out.json]
"""
import argparse, collections, glob, json, os, statistics, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from stratify_l29 import has_cmdline_atom  # noqa: E402

RES = ("timeout", "MemoryError")
R_V4_1 = {("makecab", 0), ("adfind", 0), ("extrac32", 0), ("expand", 1)}   # L32: Sed with U+0149


def unit_class(rec):
    if rec is None:
        return "NOT_RUN", None
    if "error" in rec:
        e = str(rec["error"])
        if e in RES or "out of memory" in e or "exit=-9" in e:
            return "RESOURCE_LIMITED", e[:40]
        return "OTHER_ERROR", e[:80]
    outs = [g.get("outcome") for g in rec.get("groups", [])]
    if any(o and o.startswith("CHECKER_ERROR") for o in outs):
        bad = [o for o in outs if o and o.startswith("CHECKER_ERROR")]
        return ("RESOURCE_LIMITED" if all("memory" in o or "-9" in o for o in bad) else "OTHER_ERROR"), bad[0][:60]
    if outs and all(o in ("VERIFIED least", "INFEASIBLE") for o in outs):
        if "VERIFIED least" not in outs:
            return "NO_FEASIBLE_GROUP", None
        v = [g for g in rec["groups"] if g.get("outcome") == "VERIFIED least"]
        return ("CERTIFIED", "ALREADY_ROBUST" if all(g.get("already_robust_for_tau_plus") for g in v) else "REPAIRED")
    return "OTHER_ERROR", f"group outcomes {sorted(set(map(str, outs)))}"[:80]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run"); ap.add_argument("--rules", required=True); ap.add_argument("--json")
    ap.add_argument("--v3-records")
    a = ap.parse_args()
    cl, plan, recs, dup = {}, {}, {}, 0
    for sd in sorted(glob.glob(os.path.join(a.run, "shard-*"))):
        e0 = os.path.join(sd, "e0_universal_records.jsonl")
        for l in (open(e0, encoding="utf-8") if os.path.exists(e0) else []):
            r = json.loads(l)
            if r["rule"] not in cl:
                cl[r["rule"]] = has_cmdline_atom(os.path.join(a.rules, r["rule"]))
            if not cl[r["rule"]]:
                continue
            for pr in r.get("profiles", []):
                k = json.dumps([r["rule"], r["title"], r["tool"], pr["profile"], "trimmed"])
                d = pr.get("trimmed") or {}
                plan[k] = {"tool": r["tool"], "profile": int(pr["profile"]),
                           "p3": (r.get("hardening") or {}).get("p3"), "modelled": len(pr.get("modelled", [])),
                           "e0_s": d.get("seconds") or 0, "v3": d.get("verdict"), "shard": os.path.basename(sd)}
        for f in glob.glob(os.path.join(sd, "least_records_part*.jsonl")):
            for l in open(f, encoding="utf-8"):
                r = json.loads(l); k = json.dumps(r["key"])
                dup += k in recs
                recs[k] = r
    out = {"planned": len(plan), "records": len(recs), "duplicate_keys": dup,
           "records_outside_plan": len(set(recs) - set(plan))}
    cls, sub, why = collections.Counter(), collections.Counter(), collections.Counter()
    hcl = collections.Counter(); by = collections.defaultdict(list); claim = collections.Counter()
    for k, p in plan.items():
        c, s = unit_class(recs.get(k))
        cls[c] += 1
        excluded = (p["tool"], p["profile"]) in R_V4_1
        claim[("excluded_R-v4-1:" if excluded else "") + c] += 1
        if c == "CERTIFIED":
            sub[s] += 1
            if s == "REPAIRED" and not excluded:
                v = [g.get("hardened_contains_least") for g in recs[k]["groups"] if g.get("outcome") == "VERIFIED least"]
                hcl[f"omega_p3={p['p3']}|" + ("all_true" if all(x is True for x in v) else ("some_false" if any(x is False for x in v) else "not_compared"))] += 1
        elif s:
            why[f"{c}: {s}"] += 1
        by["certified" if c == "CERTIFIED" else ("censored" if c in ("RESOURCE_LIMITED", "NOT_RUN") else "other")].append(p)
    n = len(plan) or 1
    nc = sum(v for k, v in claim.items() if not k.startswith("excluded")) or 1
    out.update({"classes": dict(cls), "certified_split": dict(sub), "why": dict(why),
                "attempted_share": sum(1 for k in plan if k in recs) / n,
                "claim_classes": dict(claim), "claim_denominator": nc,
                "claim_certified_share": claim["CERTIFIED"] / nc,
                "claim_reachable_bound": (claim["CERTIFIED"] + claim["RESOURCE_LIMITED"] + claim["NOT_RUN"]) / nc,
                "hardened_contains_least_REPAIRED_by_omega_p3": dict(hcl),
                "certified_share": cls["CERTIFIED"] / n,
                "reachable_bound": (cls["CERTIFIED"] + cls["RESOURCE_LIMITED"] + cls["NOT_RUN"]) / n})
    prof = {}
    for g, ps in by.items():
        if not ps:
            continue
        prof[g] = {"n": len(ps), "e0_s_median": statistics.median(x["e0_s"] for x in ps),
                   "modelled_median": statistics.median(x["modelled"] for x in ps),
                   "v3": dict(collections.Counter(str(x["v3"]) for x in ps)),
                   "top_tools": collections.Counter(x["tool"] for x in ps).most_common(8)}
    out["censoring_profile"] = prof
    if a.v3_records:
        v3 = {}
        for l in open(a.v3_records, encoding="utf-8"):
            r = json.loads(l)
            for pr in r.get("profiles", []):
                v3[json.dumps([r["rule"], r["title"], r["tool"], pr["profile"], "trimmed"])] = (pr.get("trimmed") or {}).get("verdict")
        agr = collections.Counter()
        for k, p in plan.items():
            a3, b3 = v3.get(k, "MISSING"), p["v3"]
            if a3 == b3:
                agr["same"] += 1
            elif {a3, b3} & {"TIMEOUT", "ERROR", "MISSING", None}:
                agr["vs_timeout_error_or_missing"] += 1
            else:
                agr[f"DIFFERENT {a3}->{b3}"] += 1
        out["e0_replication_vs_A_v3"] = dict(agr)
    if a.json:
        json.dump(out, open(a.json, "w", encoding="utf-8"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
