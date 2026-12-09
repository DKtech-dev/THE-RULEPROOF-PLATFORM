"""E2 aggregate tallies: unit outcomes, group outcomes, E3 closure, H4/H5 split by OMEGA's P3
claim (account C, WS-C2). Reads private record files, writes aggregates only (no keys).

Population rules (fixed here, before the merged results exist):
  - Units: every record given, by outcome (completed, timeout, MemoryError, worker died, other)
    and by host label (shard records: host.account; A's records: "A").
  - Primary group population: groups of COMPLETED units. Groups from timed-out or failed units
    (partial_groups) are tallied separately, never pooled with the primary numbers.
  - Group outcome: VERIFIED least / CHECKER_ERROR / INFEASIBLE / SOLVER_UNKNOWN / other /
    no outcome (the task stopped before the check finished).
  - H4 (hardened contains least) and H5 (hardened equals least): groups where the comparison
    ran, split by OMEGA's v3 P3 claim for the (rule, tool) record: true / false / null /
    no hardening. Reported over all compared groups and over those whose least certificate is
    VERIFIED. Groups within one unit share a rule, so unit-level counts are given as well
    (a unit counts as H4-true when every compared group is).
  - E3: groups with `least_closed` true / false / null; for null, whether the one-sided
    fallback ran and its outcome. Undecided is never counted as closed.
Intervals: exact 95% Clopper-Pearson on counts of groups (and of units); groups are not
independent, so the unit-level interval is the conservative one.

  python e2_tallies.py --v3 V3.jsonl --e2 LABEL=FILE [--e2 LABEL=FILE ...] --out tallies.json
"""
from __future__ import annotations

import argparse
import collections
import json
import math


def _binom_cdf(k, n, p):
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k + 1))


def cp(k, n, alpha=0.05):
    """Exact Clopper-Pearson interval for k successes in n, by bisection on the binomial CDF."""
    if n == 0:
        return None

    def solve(f):
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = (lo + hi) / 2
            if f(mid):
                hi = mid
            else:
                lo = mid
        return (lo + hi) / 2
    lower = 0.0 if k == 0 else solve(lambda p: 1 - _binom_cdf(k - 1, n, p) >= alpha / 2)
    upper = 1.0 if k == n else solve(lambda p: _binom_cdf(k, n, p) <= alpha / 2)
    return [round(lower, 4), round(upper, 4)]


def frac(k, n):
    return {"k": k, "n": n, "share": round(k / n, 4) if n else None, "cp95": cp(k, n)}


def group_outcome(g):
    o = g.get("outcome")
    if o is None:
        return "no outcome"
    for p in ("VERIFIED least", "CHECKER_ERROR", "INFEASIBLE", "SOLVER_UNKNOWN", "REJECTED",
              "MALFORMED"):
        if o.startswith(p):
            return p
    return "other"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--v3", required=True)
    ap.add_argument("--e2", action="append", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    p3 = {}
    for line in open(a.v3, encoding="utf-8"):
        r = json.loads(line)
        h = r.get("hardening")
        p3[(r["rule"], r["title"], r["tool"])] = ("no hardening" if not h or "p3" not in h else
                                                 json.dumps(h["p3"]))
    units = collections.Counter()
    by_host = collections.defaultdict(collections.Counter)
    gout = {"completed": collections.Counter(), "partial": collections.Counter()}
    h4 = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    h4_units = collections.defaultdict(collections.Counter)
    e3 = collections.Counter()
    seen = set()
    for spec in a.e2:
        label, path = spec.split("=", 1)
        for line in open(path, encoding="utf-8"):
            r = json.loads(line)
            k = tuple(r["key"])
            if k in seen:
                raise SystemExit(f"duplicate unit across inputs ({label})")
            seen.add(k)
            err = r.get("error")
            uo = ("completed" if not err else "timeout" if err == "timeout" else
                  "MemoryError" if err == "MemoryError" else
                  "worker died" if err.startswith("worker died") else "other error")
            units[uo] += 1
            host = (r.get("host") or {}).get("account") or r.get("shard") or label
            by_host[host][uo] += 1
            pop = "completed" if uo == "completed" else "partial"
            groups = r.get("groups") if pop == "completed" else r.get("partial_groups", [])
            claim = p3.get((k[0], k[1], k[2]), "not in v3")
            unit_h4 = []
            for g in groups or []:
                go = group_outcome(g)
                gout[pop][go] += 1
                if "hardened_contains_least" in g:
                    for sub in ("all compared", "least VERIFIED"):
                        if sub == "least VERIFIED" and go != "VERIFIED least":
                            continue
                        h4[pop][(claim, sub)]["H4 true" if g["hardened_contains_least"]
                                              else "H4 false"] += 1
                        h4[pop][(claim, sub)]["H5 true" if g.get("hardened_equals_least")
                                              else "H5 false"] += 1
                    unit_h4.append(g["hardened_contains_least"])
                if pop == "completed" and go == "VERIFIED least":
                    lc = g.get("least_closed", "not attempted")
                    if lc is True:
                        e3["closed (exact)"] += 1
                    elif lc is False:
                        e3["not closed (exact)" if g.get("closure_refutation_outcome") is None
                           else "not closed (certified refutation)"] += 1
                    elif lc is None:
                        ref = g.get("closure_refutation") or {}
                        e3["undecided: fallback budget" if "budget" in ref else
                           "undecided: all samples passed" if ref.get("tested") else
                           "undecided: other"] += 1
                    else:
                        e3["closure not attempted"] += 1
            if pop == "completed" and unit_h4:
                h4_units[claim]["units H4 true (all groups)" if all(unit_h4) else
                                "units H4 false (some group)"] += 1
    out = {"units": dict(units), "units_by_host": {h: dict(c) for h, c in by_host.items()},
           "units_completed": frac(units["completed"], sum(units.values())),
           "groups": {p: dict(c) for p, c in gout.items()},
           "e3_verified_groups_of_completed_units": dict(e3),
           "h4_h5": {}, "h4_units_completed": {c: dict(v) for c, v in h4_units.items()}}
    for pop, d in h4.items():
        for (claim, sub), c in sorted(d.items()):
            n = c["H4 true"] + c["H4 false"]
            out["h4_h5"][f"{pop} | P3={claim} | {sub}"] = {
                "H4": frac(c["H4 true"], n), "H5": frac(c["H5 true"], n)}
    nv = sum(e3.values())
    out["e3_closed_share"] = frac(e3["closed (exact)"], nv)
    out["e3_refuted_share"] = frac(e3["not closed (exact)"] + e3["not closed (certified refutation)"], nv)
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
