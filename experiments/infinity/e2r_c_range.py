#!/usr/bin/env python3
"""R-C-4 amendments A3 and A4 (registry): C's E2-R part 0 ends at part-0 position 191.

Part-0 positions are 0-based, in ascending R-C-4 rank among part-0 units (the order of the
population file). C runs positions 0..191. B runs 192..231 and A runs 232..246 with
`e2r_a_share.py`.

This file runs C's wrapper `exp_certify_e2r.py` unchanged: the same population, rank, budget,
stop time, settings and record format. The only change, as in `e2r_a_share.py`, is which units
the wrapper treats as part 0 in this process. Its `part_of` is replaced by one that returns:
- 0 for part-0 positions 0..HI (HI = 191);
- 2 for higher part-0 positions, which the wrapper then skips;
- 1 for part 1.
A recorded unit's `e2r.part` is therefore its true parity, 0.

Units already recorded are skipped by the wrapper's normal resume. This process starts no unit
at position 192 or above. When positions 0..191 are recorded, it exits.

  python e2r_c_range.py <exp_certify_e2r.py run arguments> --part 0
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import exp_certify_e2r as e2r

HI = 191  # fixed by amendment A3/A4; not a parameter


def main():
    argv = sys.argv[1:]
    if "--part" not in argv or argv[argv.index("--part") + 1] != "0":
        raise SystemExit("e2r_c_range: only for --part 0")
    pop_path = argv[argv.index("--population") + 1]
    real = e2r.part_of
    with open(pop_path, encoding="utf-8") as fh:
        p0 = [tuple(p["key"]) for p in map(json.loads, fh) if real(tuple(p["key"])) == 0]
    mine = {k for i, k in enumerate(p0) if i <= HI}
    print(f"c-range: part-0 positions 0-{HI}: {len(mine)} of {len(p0)} part-0 units", flush=True)

    def part_of(k):
        k = tuple(k)
        if k in mine:
            return 0
        return 1 if real(k) == 1 else 2

    e2r.part_of = part_of
    e2r.main(["run"] + argv)


if __name__ == "__main__":
    main()
