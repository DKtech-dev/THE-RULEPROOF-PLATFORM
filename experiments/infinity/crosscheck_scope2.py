"""E10-X: fresh-seed cross-check of the scope-(ii) ROBUST verdicts (finding R6-1).

The v3 cross-check (`experiments/robustness/exp_crosscheck.py`) seeds each check with
"<key>|<profile>|<domain>|<kind>". Restricting its existing records to the units that E10
found STILL_ROBUST therefore re-reads the same samples. This run draws new ones. It runs the
unchanged cross-check, with two differences:
- every seed is salted (`--salt`), so all samples are new;
- the plan keeps only the ROBUST checks of units that E10 found STILL_ROBUST (no P3 checks).

The cross-check's matched commands are not restricted to the tool's basename (half of them
are drawn from the rule's whole language), so it tests scope (ii) as it stands.

  python crosscheck_scope2.py --records <v3 universal_records.jsonl> --e10 <first_token_records.jsonl> \
      --rules DIR --models DIR --out DIR [--salt s2] [--jobs 2] [--timeout 300]
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROB = os.path.join(HERE, "..", "robustness")
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
sys.path.insert(0, ROB)

import exp_crosscheck as xx  # noqa: E402


def main(argv):
    def pop(flag, default=None):
        if flag in argv:
            i = argv.index(flag)
            v = argv[i + 1]
            del argv[i:i + 2]
            return v
        return default
    salt = pop("--salt", "s2")
    e10 = pop("--e10")
    keep = {tuple(r["key"]) for r in map(json.loads, open(e10, encoding="utf-8"))
            if r["outcome"] == "STILL_ROBUST"}
    plan0 = xx.plan

    def plan(path):
        todo = {}
        for key, items in plan0(path).items():
            it = [t for t in items if t[0] == "robust"
                  and (key[0], key[1], key[2], int(t[1]), t[2]) in keep]
            if it:
                todo[key] = it
        return todo

    run0 = xx.check_pair

    def check_pair(rule, judge, p, dom, ncmd, nout, seed):
        return run0(rule, judge, p, dom, ncmd, nout, f"{seed}|salt={salt}")

    xx.plan = plan
    xx.check_pair = check_pair
    xx.main(argv)


if __name__ == "__main__":
    main(sys.argv[1:])
