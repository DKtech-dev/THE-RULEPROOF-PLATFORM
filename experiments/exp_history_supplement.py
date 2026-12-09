"""E10 supplement: re-run certificates and add detection-logic verdicts at the final commit.

E10's diff verdicts come from the commit it started at. Later commits extended the certificate
fragment, made the parser stricter where pySigma rejects input, and added the detection-logic
comparison for edits that change the logsource. This script re-runs diff on every
detection-changing pair at the current commit, records any verdict that differs from E10's,
exports and verifies a certificate (30 s cap) for every EQUIVALENT, BROADENED and NARROWED
verdict, and adds the detection-logic verdict for logsource-only edits. The final verdicts are
this script's; E10 contributes the baselines (pySigma queries, Z3) for the pairs whose verdict
is unchanged.

Usage: exp_history_supplement.py <sigma_repo> <e10.json> <out.json> [--workers 4]
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import multiprocessing
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import exp_history  # noqa: E402


def work(row, seconds, cert_seconds):
    from ruleproof import analyses as A, clear_caches
    from ruleproof.limits import WallTimeout, wall_limit
    from ruleproof.sigma import compile_rule, load_yaml_docs
    clear_caches()
    old, new = exp_history._blob(row["old"]), exp_history._blob(row["new"])
    a, b = (compile_rule(load_yaml_docs(x.decode("utf-8"))[0], row["path"]) for x in (old, new))
    out = {"commit": row["commit"], "path": row["path"], "old": row["old"], "new": row["new"],
           "recorded": row["verdict"]}
    try:
        with wall_limit(seconds) as deadline:
            result = A.diff(a, b, {"deadline": deadline})
        out["verdict"] = result["verdict"]
        if result.get("logsource_change"):
            out["detection_logic"] = result["logsource_change"]["detection_logic"]
    except WallTimeout:
        out["verdict"] = "UNDETERMINED"
    if out["verdict"] in ("EQUIVALENT", "BROADENED", "NARROWED"):
        claim = {"EQUIVALENT": ("equivalent", (old, new)), "BROADENED": ("subsumes", (old, new)),
                 "NARROWED": ("subsumes", (new, old))}[out["verdict"]]
        out["certificate"] = exp_history._certificate(claim[1], claim[0], cert_seconds)
    return out


def _run(task):
    return work(*task)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("e10")
    ap.add_argument("out")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--rule-seconds", type=float, default=5.0)
    ap.add_argument("--cert-seconds", type=float, default=30.0)
    args = ap.parse_args()
    code = subprocess.run(["git", "-C", HERE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    rows = json.load(open(args.e10))["rows"]
    todo = [r for r in rows if r.get("outcome") == "detection-changed"]
    print(f"{len(todo)} pairs to supplement at {code}", flush=True)
    results, start = [], time.time()
    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(args.workers, mp_context=ctx, initializer=exp_history._init,
                             initargs=(args.repo,)) as pool:
        futures = [pool.submit(_run, (r, args.rule_seconds, args.cert_seconds)) for r in todo]
        for i, future in enumerate(as_completed(futures), 1):
            try:
                results.append(future.result())
            except Exception as exc:  # noqa: BLE001
                results.append({"error": repr(exc)[:200]})
            if i % 500 == 0:
                print(f"{i}/{len(todo)} in {time.time() - start:.0f}s", flush=True)
    with open(args.out, "w") as stream:
        json.dump({"ruleproof_commit": code, "elapsed_s": round(time.time() - start, 1), "rows": results}, stream)
    print(f"done in {time.time() - start:.0f}s")


if __name__ == "__main__":
    main()
