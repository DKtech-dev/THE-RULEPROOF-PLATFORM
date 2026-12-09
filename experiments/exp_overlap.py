"""E11: repository-wide overlap on a rule corpus.

Runs `ruleproof overlap` semantics on every rule, certifies each finding with the separate
checker, and applies SigmaHQ CI's own duplicate test (raw `detection` + `logsource` equality,
tests/test_rules.py::test_duplicate_detections) as the conventional baseline.

Usage: exp_overlap.py <rules_dir> <out.json> [--sample 10 --seed 11]
"""
import argparse
import glob
import json
import os
import random
import resource
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from ruleproof.overlap import attach_certificates, overlap  # noqa: E402
from ruleproof.sigma import load_rules  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rules")
    ap.add_argument("out")
    ap.add_argument("--sample", type=int, default=10)
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()
    code = subprocess.run(["git", "-C", HERE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    start = time.time()
    paths = sorted(glob.glob(os.path.join(args.rules, "**", "*.yml"), recursive=True))
    rules = [rule for path in paths for rule in load_rules(path)]
    loaded = time.time() - start
    start = time.time()
    result = overlap(rules)
    analysed = time.time() - start
    start = time.time()
    attach_certificates(result["findings"], seconds=30.0)
    certified = time.time() - start
    by_path = {rule.path: rule for rule in rules}
    for finding in result["findings"]:
        a, b = by_path[finding["rule"]["path"]], by_path[finding["by"]["path"]]
        finding["sigmahq_ci_duplicate"] = (a.doc.get("detection") == b.doc.get("detection")
                                           and a.doc.get("logsource") == b.doc.get("logsource"))
    sample = random.Random(args.seed).sample(result["findings"], min(args.sample, len(result["findings"])))
    head = subprocess.run(["git", "-C", args.rules, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    out = {"sigma_commit": head, "ruleproof_commit": code,
           "files": len(paths), "seconds": {"load": round(loaded, 1), "overlap": round(analysed, 1),
                                            "certificates": round(certified, 1)},
           "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
           "review_sample": [{"rule": f["rule"]["path"], "by": f["by"]["path"], "kind": f["kind"]} for f in sample],
           **result}
    with open(args.out, "w") as stream:
        json.dump(out, stream, indent=1, default=str)
    certs = [c for f in result["findings"] for c in f["certificate"]]
    print(json.dumps({"stats": result["stats"], "findings": len(result["findings"]),
                      "kinds": {k: sum(f["kind"] == k for f in result["findings"]) for k in
                                ("duplicate", "redundant", "refinement", "subsumed")},
                      "certificates": len(certs), "verified": sum(c["verified"] for c in certs),
                      "ci_duplicates": sum(f["sigmahq_ci_duplicate"] for f in result["findings"]),
                      "seconds": out["seconds"], "peak_rss_mib": out["peak_rss_mib"]}, indent=1))


if __name__ == "__main__":
    main()
