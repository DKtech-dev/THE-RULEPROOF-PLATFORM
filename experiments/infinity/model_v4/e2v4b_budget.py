#!/usr/bin/env python3
"""E2-v4-B (registry): the E2-v4 run-2 units censored for budget, at 3,600 s and 12 GiB.

exp_certify_v4_census.py unchanged, except that (1) ``exp_certify.MEMORY`` is 12 GiB and (2) the
plan keeps only the units of one shard of the E2-v4-B unit file, identified by
SHA-256("E2-v4-B/unit/v1/" + json.dumps(key)). Run as one process, not in parts (one unit at a
time, so that the 12 GiB cap fits the runner). Frozen code is not edited. Same pattern as
e2v4_h4_memretry.py (E2-v4 amendment A3).

  python e2v4b_budget.py --units U.json --shard N --mode least --records R --rules DIR \
      --models DIR --out DIR --domain trimmed --closure --timeout 3600
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import exp_certify_v4_census as census  # noqa: E402

xc = census.xc
xc.MEMORY = 12 * 1024 ** 3


def unit_id(key):
    return hashlib.sha256(("E2-v4-B/unit/v1/" + json.dumps(key)).encode()).hexdigest()


def _take(a, name):
    i = a.index(name)
    v = a[i + 1]
    del a[i:i + 2]
    return v


def main():
    a = sys.argv[1:]
    units_path, shard = _take(a, "--units"), int(_take(a, "--shard"))
    with open(units_path, encoding="utf-8") as fh:
        want = set(json.load(fh)["shards"][shard]["units"])
    os.environ["E2V4_PART"] = "0/1"
    base = census.plan_census

    def plan(records_path, mode):
        return [t for t in base(records_path, mode)
                if unit_id([t[0][0], t[0][1], t[1], t[2], t[3]]) in want]

    xc.plan = plan
    xc.main(a)


if __name__ == "__main__":
    main()
