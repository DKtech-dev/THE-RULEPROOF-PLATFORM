#!/usr/bin/env python3
"""E9 post-hoc analysis (amendment A3; written after run 1's results were seen): classify each
non-equivalent variant of a run with diagnostics (run 2 onwards). The registered counts are not
changed; this only explains them.

  ECHO_CASE  the normalised outputs differ only in letter case (the program echoes an argument);
  ECHO_PATH  they are equal after lower-casing, replacing every path that ends in the fixture
             file name by <PATH>, and collapsing runs of spaces (the program echoes the path
             spelling it was given; icacls also pads its columns to the echoed path's length);
  BEHAVIOUR  any other difference, a different exit code, or a timeout.
Only the first 240 characters of each output were kept, so ECHO_* is judged on that prefix.

  python classify_nonequiv.py results.csv > posthoc.json
"""
import csv
import json
import re
import sys
from collections import Counter

PATH = re.compile(r"""[^\s|'"]*fixture\.(txt|cab|vbs)""", re.I)


def norm(s):
    return re.sub(r" +", " ", PATH.sub("<PATH>", s.lower()))


def main():
    rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8-sig")))
    run = [r for r in rows if r["category"] != "exe_not_found"]
    cls = Counter()
    cells = {}
    for r in run:
        if r["equivalent"] == "True":
            c = "EQUIVALENT"
        elif r["category"] == "output_differs" and r["out_eq_ignorecase"] == "True":
            c = "ECHO_CASE"
        elif r["category"] == "output_differs" and norm(r["orig_out_head"]) == norm(r["var_out_head"]):
            c = "ECHO_PATH"
        else:
            c = "BEHAVIOUR"
        cls[c] += 1
        if c != "EQUIVALENT":
            cells.setdefault(f"{r['tool']}::{r['scenario']}", Counter())[c] += 1
    print(json.dumps({"variants_run": len(run), "classes": dict(cls),
                      "behaviour_or_echo_by_cell": {k: dict(v) for k, v in sorted(cells.items())}}, indent=1))


if __name__ == "__main__":
    main()
