"""E14: certificate coverage and cost on a rule corpus.

For every rule file holding one rule document:
  fragment   is the rule inside the literal (v1) or item (v2) certificate fragment?
  stress     certify the rule equivalent to a byte-identical copy and verify the proof; record
             generation time, verification time and size (a 10 s generation cap per rule)
Certificate coverage is reported separately from solver coverage: a rule outside the fragment
still has solver verdicts with replayed witnesses, but no independently checkable proof.

Usage: exp_certificates.py <rules_dir> <out.json> [--workers 4 --cap 10]
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import glob
import json
import multiprocessing
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))


def analyse(path, cap):
    from ruleproof import certificate as C
    from ruleproof.limits import WallTimeout, wall_limit
    row = {"path": path}
    try:
        C._query([path], "unsat", "scalar-v1")
        row["fragment"] = "v1"
    except C.CertificateError as first:
        try:
            C._query_v2([path], "unsat", "scalar-v1")
            row["fragment"] = "v2"
        except C.CertificateError as exc:
            row["fragment"] = None
            row["reason"] = str(exc)[:90]
            row["v1_reason"] = str(first)[:90]
    if row["fragment"] is None:
        return row
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, "copy.yml")
        shutil.copyfile(path, copy)
        start = time.perf_counter()
        try:
            with wall_limit(cap):
                proof = C.certify([path, copy], "equivalent")
                payload = C.serialize(proof)
        except WallTimeout:
            row["stress"] = "generation cap"
            return row
        except C.CertificateError as exc:
            row["stress"] = f"not certified: {str(exc)[:60]}"
            return row
        row["generate_s"] = time.perf_counter() - start
        start = time.perf_counter()
        try:
            C.verify(json.loads(payload),
                     [path, copy], claim="equivalent")
            row["stress"] = "verified"
        except C.CertificateError as exc:
            row["stress"] = f"rejected: {exc}"
        row["verify_s"] = time.perf_counter() - start
        row["bytes"] = len(payload)
    return row


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))] if values else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rules")
    ap.add_argument("out")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--cap", type=float, default=10.0)
    args = ap.parse_args()
    code = subprocess.run(["git", "-C", HERE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    paths = sorted(glob.glob(os.path.join(args.rules, "**", "*.yml"), recursive=True))
    rows, start = [], time.time()
    with ProcessPoolExecutor(args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        for future in as_completed([pool.submit(analyse, p, args.cap) for p in paths]):
            rows.append(future.result())
    rows.sort(key=lambda r: r["path"])
    inside = [r for r in rows if r["fragment"]]
    verified = [r for r in inside if r.get("stress") == "verified"]
    reasons = {}
    for r in rows:
        if not r["fragment"]:
            key = r["reason"].split(":")[0]
            reasons[key] = reasons.get(key, 0) + 1
    summary = {
        "ruleproof_commit": code, "rules": len(rows), "elapsed_s": round(time.time() - start, 1),
        "fragment": {"v1": sum(r["fragment"] == "v1" for r in rows), "v2": sum(r["fragment"] == "v2" for r in rows),
                     "outside": len(rows) - len(inside), "coverage_pct": round(100 * len(inside) / len(rows), 1)},
        "outside_reasons": dict(sorted(reasons.items(), key=lambda kv: -kv[1])),
        "stress": {"verified": len(verified), "generation_cap": sum(r.get("stress") == "generation cap" for r in inside),
                   "rejected": sum(str(r.get("stress", "")).startswith("rejected") for r in inside),
                   "other": sum(str(r.get("stress", "")).startswith("not certified") for r in inside)},
        "generate_s": {"p50": pct([r["generate_s"] for r in verified], .5), "p95": pct([r["generate_s"] for r in verified], .95),
                       "max": max((r["generate_s"] for r in verified), default=None)},
        "verify_s": {"p50": pct([r["verify_s"] for r in verified], .5), "p95": pct([r["verify_s"] for r in verified], .95),
                     "max": max((r["verify_s"] for r in verified), default=None)},
        "bytes": {"p50": pct([r["bytes"] for r in verified], .5), "p95": pct([r["bytes"] for r in verified], .95),
                  "max": max((r["bytes"] for r in verified), default=None)},
    }
    with open(args.out, "w") as stream:
        json.dump(dict(summary, rows=rows), stream, indent=1)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
