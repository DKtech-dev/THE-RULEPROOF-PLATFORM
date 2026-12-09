"""E2-ext survival over S (account C; R-C-1 with the registry's "Censoring and estimands for
E2-R and E2-ext", 2026-12-07 01:39 UTC). Written before any E2-ext outcome existed.
Aggregates only.

S is the set of E2 units with error == "timeout" in the given E2 record files (all hosts).
E2-ext runs S in ascending rank u(k) (two parities); u* is the smallest rank in S started in
neither part, and the attempted prefix is every unit of S with rank below u*.

For the attempted prefix, the step survival curve gives the share of units NOT yet certified
(every group VERIFIED least) by run time t, for t in {0, 300, 600, 900, 1200, 1500, 1800} s and
at every observed certification time. By construction every unit of S was uncertified at 900 s
in E2; the E2-ext value at 900 s re-measures that on C's host. A unit that is certified only
after a memory-guard pause, or that is not certified at 1800 s, stays in the curve. "Decided
share among units that finished" is never reported alone: the curve's denominator is the whole
attempted prefix, and the counts of units not certified at 1800 s are split into
resource-limited and decided-not-certified (e2r_tallies.classify).

  python e2ext_survival.py --e2 A=FILE --e2 C1=FILE ... --ext FILE [--ext FILE] --out out.json
"""
from __future__ import annotations

import argparse
import collections
import json

from e2_tallies import frac
from e2r_tallies import classify
from exp_certify_ext import rank


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--e2", action="append", required=True)
    ap.add_argument("--ext", action="append", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    S = set()
    for spec in a.e2:
        _, path = spec.split("=", 1)
        for line in open(path, encoding="utf-8"):
            r = json.loads(line)
            if r.get("error") == "timeout":
                S.add(tuple(r["key"]))
    order = sorted(S, key=rank)
    pos = {k: i for i, k in enumerate(order)}
    recs = {}
    for path in a.ext:
        for line in open(path, encoding="utf-8"):
            r = json.loads(line)
            k = tuple(r["key"])
            if k not in pos:
                raise SystemExit("an E2-ext record is not in S")
            recs[k] = r
    ustar = next(i for i in range(len(order) + 1) if i >= len(order) or order[i] not in recs)
    prefix = order[:ustar]
    times, cls = [], collections.Counter()
    for k in prefix:
        r = recs[k]
        c = classify(r)
        cls[c] += 1
        if c == "certified":
            times.append(r.get("seconds"))
    n = len(prefix)
    grid = sorted({0, 300, 600, 900, 1200, 1500, 1800} | {round(t, 1) for t in times if t})
    curve = [{"t_s": t, "not_certified": frac(n - sum(1 for x in times if x is not None and x <= t), n)}
             for t in grid]
    out = {"S": len(S), "attempted_prefix": n, "u_star_index": ustar,
           "records_beyond_prefix": len(recs) - n,
           "classes_at_1800s": dict(cls), "survival": curve}
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
