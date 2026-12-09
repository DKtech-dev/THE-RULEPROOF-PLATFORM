#!/usr/bin/env python3
"""R-C-4 amendment A3 (registry): A's host takes the top of E2-R part 0.

C runs part 0 (247 units) in ascending order of its part-0 position. Units at part-0 position
CUT = 192 and above are run on A's host instead, by J of M processes (position - CUT) mod M == J,
each in ascending order. Everything else is C's wrapper `exp_certify_e2r.py`, copied unchanged from
C's branch (commit c96b44d): population, rank, budget, stop time, settings and record format. The
only change is which units the wrapper treats as part 0 in this process: its own `part_of` is
replaced by one that returns 0 for this process's units, 2 for the other part-0 units (so the
wrapper skips them) and 1 for part 1. A recorded unit's `e2r.part` is therefore its true parity, 0.

  E2R_SHARE="J/M" python e2r_a_share.py <exp_certify_e2r.py run arguments> --part 0

Amendment A4 (registry): optional E2R_RANGE="LO-HI" restricts the process to part-0 positions
LO..HI inclusive, with (position - LO) mod M == J. Without it, LO = CUT and there is no upper
bound (A3 as registered). B runs 192-231, A runs 232-246.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import exp_certify_e2r as e2r

CUT = 192


def main():
    argv = sys.argv[1:]
    J, M = map(int, os.environ["E2R_SHARE"].split("/"))
    pop_path = argv[argv.index("--population") + 1]
    real = e2r.part_of
    with open(pop_path, encoding="utf-8") as fh:
        p0 = [tuple(p["key"]) for p in map(json.loads, fh) if real(tuple(p["key"])) == 0]
    lo, hi = CUT, len(p0) - 1
    if os.environ.get("E2R_RANGE"):
        lo, hi = map(int, os.environ["E2R_RANGE"].split("-"))
        if lo < CUT or hi < lo:
            raise SystemExit(f"E2R_RANGE {lo}-{hi} must lie within positions >= {CUT}")
    mine = {k for i, k in enumerate(p0) if lo <= i <= hi and (i - lo) % M == J}
    print(f"share: part-0 positions {lo}-{hi}, process {J}/{M}: {len(mine)} units", flush=True)

    def part_of(k):
        k = tuple(k)
        if k in mine:
            return 0
        return 1 if real(k) == 1 else 2

    e2r.part_of = part_of
    e2r.main(["run"] + argv)


if __name__ == "__main__":
    main()
