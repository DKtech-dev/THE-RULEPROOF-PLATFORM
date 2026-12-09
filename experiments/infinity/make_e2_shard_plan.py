"""Write the frozen E2 shard plan (coordination/e2/E2_SHARD_PLAN_v<N>.json).

The unit list is E2's own: `exp_certify.plan(records, "least")`, restricted to the trimmed domain and
sorted with the same stable key (`--order small`). Owners:
- positions below `--a-until`: A (the run started 2026-12-05 18:46 UTC; it continues until that
  position, then stops at a unit boundary);
- positions from `--a-until` on: round robin over `--shards`, in plan order.
The script checks that the units A has already recorded are exactly the first positions of the
list, so the plan agrees with the running process. Calibration units are taken from A's
finished units; a shard re-runs them only to measure its machine, and they are never merged.

  python make_e2_shard_plan.py --records <v3 universal_records.jsonl> --done <A least_records.jsonl> \
      --a-until 160 --shards B1,B2,C1,C2 --out coordination/e2/E2_SHARD_PLAN_v1.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import exp_certify as xc  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--done", required=True)
    ap.add_argument("--a-until", type=int, required=True)
    ap.add_argument("--shards", required=True)
    ap.add_argument("--calibration", default="")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    todo = [t for t in xc.plan(a.records, "least") if t[3] == "trimmed"]
    todo.sort(key=lambda t: t[5])
    keys = [[t[0][0], t[0][1], t[1], t[2], t[3]] for t in todo]
    done = [json.loads(line)["key"] for line in open(a.done, encoding="utf-8")]
    if keys[:len(done)] != done:
        sys.exit("A's records are not a prefix of the plan order: refusing to write a plan")
    if len(set(map(tuple, keys))) != len(keys):
        sys.exit("duplicate unit keys in the plan")
    shards = a.shards.split(",")
    units = []
    for i, k in enumerate(keys):
        owner = "A" if i < a.a_until else shards[(i - a.a_until) % len(shards)]
        units.append({"pos": i, "key": k, "owner": owner,
                      "status_at_plan": "done_by_A" if i < len(done) else "todo"})
    cal = []
    for c in filter(None, a.calibration.split(";")):
        tool, rule = c.split("|")
        for i, k in enumerate(done):
            if k[0] == rule and k[2] == tool:
                cal.append({"pos": i, "key": k})
                break
    sha = hashlib.sha256(open(a.records, "rb").read()).hexdigest()
    P = {"experiment": "E2 (least repairs), registered settings: --mode least --domain trimmed "
                       "--order small --timeout 900 --closure --save-least",
         "records_sha256": sha, "n_units": len(units), "a_done_at_plan": len(done),
         "a_until": a.a_until, "shards": shards,
         "counts": {o: sum(u["owner"] == o for u in units) for o in ["A"] + shards},
         "units": units, "calibration": cal}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(P, open(a.out, "w"), indent=1)
    print(json.dumps({k: P[k] for k in ("n_units", "a_done_at_plan", "a_until", "counts")}),
          "calibration", len(cal))


if __name__ == "__main__":
    main()
