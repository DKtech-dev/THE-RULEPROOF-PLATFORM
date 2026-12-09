"""Merge E2 shard records into one record set, with the checks the shard plan requires.

Inputs: the frozen plan (`E2_SHARD_PLAN_v<N>.json`, private), A's records (written by
`exp_certify.py` before sharding, so without shard fields) and every shard's `least_records.jsonl`.
Checks, any failure is reported and stops the merge:
1. every record's key is a unit of the plan, and its owner is the shard that wrote it (A's records
   beyond its range are kept apart as `overrun`, never silently merged);
2. no unit has two records from its owner (a resumed shard writes each key once);
3. every shard record carries the plan's SHA-256 and the same code fingerprint; A's code version
   must be one whose fingerprint equals it (`--a-commit`, checked with git);
4. calibration re-runs are not merged.
Units without a record are listed as NOT_RUN. Nothing is filtered by outcome: time-outs,
memory errors, checker errors and worker deaths are all kept as recorded.

  python merge_e2_shards.py --plan PLAN --a-records A.jsonl --a-commit 9073340 \
      --shard B1=b1.jsonl --shard B2=b2.jsonl ... --out merged.jsonl --report report.json
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
from exp_certify_shard import FINGERPRINT_PATHS  # noqa: E402


def fingerprint_at(commit):
    return {p: subprocess.run(["git", "-C", ROOT, "rev-parse", f"{commit}:{p}"],
                              capture_output=True, text=True).stdout.strip() or "missing"
            for p in FINGERPRINT_PATHS}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--a-records", required=True)
    ap.add_argument("--a-commit", required=True)
    ap.add_argument("--shard", action="append", default=[])
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", required=True)
    a = ap.parse_args(argv)
    raw = open(a.plan, "rb").read()
    plan_sha = hashlib.sha256(raw).hexdigest()
    P = json.loads(raw)
    owner = {tuple(u["key"]): u["owner"] for u in P["units"]}
    pos = {tuple(u["key"]): u["pos"] for u in P["units"]}
    problems, merged, overrun = [], {}, []
    a_fp = fingerprint_at(a.a_commit)
    for line in open(a.a_records, encoding="utf-8"):
        r = json.loads(line)
        k = tuple(r["key"])
        if k not in owner:
            problems.append(f"A record not in plan: {k}")
        elif not r.get("code_version", "").startswith(a.a_commit[:7]) or "dirty" in r["code_version"]:
            problems.append(f"A record with unexpected code version {r.get('code_version')}: {k}")
        elif owner[k] != "A":
            overrun.append(r)
        elif k in merged:
            problems.append(f"duplicate A record: {k}")
        else:
            r["shard"] = "A"
            merged[k] = r
    fps = {}
    for spec in a.shard:
        name, path = spec.split("=", 1)
        for line in open(path, encoding="utf-8"):
            r = json.loads(line)
            k = tuple(r["key"])
            if r.get("plan_sha256") != plan_sha:
                problems.append(f"{name}: record from another plan: {k}")
            elif r.get("shard") != name or owner.get(k) != name:
                problems.append(f"{name}: unit not owned by {name}: {k}")
            elif k in merged:
                problems.append(f"{name}: duplicate record: {k}")
            else:
                merged[k] = r
                fp = {p: r["code_fingerprint"].get(p) for p in FINGERPRINT_PATHS}
                fps[json.dumps(fp, sort_keys=True)] = fp
                if r["code_fingerprint"].get("dirty"):
                    problems.append(f"{name}: dirty code: {k}")
    for fp in fps.values():
        if fp != a_fp:
            problems.append(f"code fingerprint differs from A's commit {a.a_commit}: {fp}")
    missing = [list(k) for k in owner if k not in merged]
    outcome = collections.Counter()
    for r in merged.values():
        outcome[r.get("error") or "completed"] += 1
    rep = {"plan_sha256": plan_sha, "units": len(owner), "merged": len(merged),
           "not_run": len(missing), "overrun_records_kept_apart": len(overrun),
           "by_shard": dict(collections.Counter(r["shard"] for r in merged.values())),
           "outcomes": dict(outcome), "problems": problems}
    json.dump(dict(rep, not_run_units=missing), open(a.report, "w"), indent=1)
    print(json.dumps(rep, indent=1))
    if problems:
        sys.exit("merge refused: see problems")
    with open(a.out, "w", encoding="utf-8") as fh:
        for k in sorted(merged, key=pos.get):
            fh.write(json.dumps(merged[k]) + "\n")


if __name__ == "__main__":
    main()
