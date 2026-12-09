#!/usr/bin/env python3
"""E2-v4 amendment A3 (registry): retry, alone and with a 10 GiB address-space cap, the units of
the A2 run that failed with MemoryError under the frozen 5 GiB cap.

exp_certify_v4_census.py unchanged, except that (1) ``exp_certify.MEMORY`` is 10 GiB and (2) the
plan keeps only the keys listed in --keys (a JSONL file of A2 error records, whose "key" field is
used). Run as one process, not in parts. Frozen code is not edited.

  python e2v4_h4_memretry.py --keys K.jsonl --mode least --records R --rules DIR --models DIR \
      --out DIR --domain trimmed --closure --timeout 900
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import exp_certify_v4_census as census

xc = census.xc
xc.MEMORY = 10 * 1024 ** 3


def main():
    a = sys.argv[1:]
    i = a.index("--keys")
    keys_path = a[i + 1]
    del a[i:i + 2]
    want = set()
    with open(keys_path, encoding="utf-8") as fh:
        for line in fh:
            want.add(json.dumps(json.loads(line)["key"]))
    os.environ["E2V4_PART"] = "0/1"
    base = census.plan_census

    def plan(records_path, mode):
        return [t for t in base(records_path, mode)
                if json.dumps([t[0][0], t[0][1], t[1], t[2], t[3]]) in want]

    xc.plan = plan
    xc.main(a)


if __name__ == "__main__":
    main()
