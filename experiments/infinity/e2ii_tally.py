"""E2-ii tallies (account C, WS-C3; registration R-C-2 with amendment A1). Aggregates only.

P-ii-1: rho_i <= rho_ii in every group where the comparison was decided.
P-ii-2 (part (a)): every unit has a group with rho_ii strictly larger than rho_i. Per unit:
  holds   - some decided group is strict;
  fails   - every group of a completed unit was decided and none is strict;
  undecided - otherwise (a group without a decided comparison, or the unit did not complete).
P-ii-3: rho_i_subset_L is true in every part-(a) group; for part (b) it must equal E2's
  already_robust_for_tau_plus for the same group (pass --e2 FILE ... to check).
A group whose comparison did not finish (MemoryError, timeout, not reached) is undecided and is
never counted for or against a prediction.

  python e2ii_tally.py --records E2II.jsonl --part a [--e2 E2_RECORDS.jsonl ...]
"""
from __future__ import annotations

import argparse
import collections
import json


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--part", choices=("a", "b"), required=True)
    ap.add_argument("--e2", action="append", default=[])
    a = ap.parse_args(argv)
    e2 = {}
    for path in a.e2:
        for line in open(path, encoding="utf-8"):
            r = json.loads(line)
            for i, g in enumerate(r.get("groups") or []):
                if "already_robust_for_tau_plus" in g:
                    e2[(tuple(r["key"]), i)] = g["already_robust_for_tau_plus"]
    u = collections.Counter()
    g = collections.Counter()
    p2 = collections.Counter()
    p3 = collections.Counter()
    for line in open(a.records, encoding="utf-8"):
        r = json.loads(line)
        err = r.get("error")
        u["completed" if not err else "timeout" if err == "timeout" else
          "MemoryError" if err == "MemoryError" else err[:30]] += 1
        groups = r.get("groups") if not err else r.get("partial_groups", [])
        strict, undecided = False, bool(err)
        for i, x in enumerate(groups or []):
            o = (x.get("outcome") or "no outcome")
            g["outcome " + ("VERIFIED least" if o.startswith("VERIFIED least") else
                            o if o == "no outcome" else o.split(" ")[0])] += 1
            if not x.get("scope_compared") or "rho_ii_subset_rho_i" not in x:
                g["comparison undecided"] += 1
                undecided = True
                if "rho_i_subset_L" in x:
                    p3["rho_i_subset_L " + str(x["rho_i_subset_L"])] += 1
                continue
            g["comparison decided"] += 1
            g["P-ii-1 rho_i<=rho_ii " + str(x["rho_i_subset_rho_ii"])] += 1
            eq = x["rho_i_subset_rho_ii"] and x["rho_ii_subset_rho_i"]
            g["rho_ii = rho_i" if eq else "rho_ii != rho_i"] += 1
            if x["rho_i_subset_rho_ii"] and not x["rho_ii_subset_rho_i"]:
                strict = True
            if a.part == "a":
                p3["rho_i_subset_L " + str(x["rho_i_subset_L"])] += 1
            else:
                ref = e2.get((tuple(r["key"]), i))
                p3["no E2 reference" if ref is None else
                   "match" if ref == x["rho_i_subset_L"] else "MISMATCH"] += 1
        p2["holds" if strict else "undecided" if undecided or not groups else "FAILS"] += 1
    out = {"units": dict(u), "groups": dict(g), "P-ii-2 units": dict(p2), "P-ii-3": dict(p3),
           "P-ii-1 violations": g["P-ii-1 rho_i<=rho_ii False"]}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
