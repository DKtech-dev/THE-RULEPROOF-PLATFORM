"""Recompute E10's pySigma query baseline for every detection-changing pair.

The first E10 pass compared converted query lists directly, so a pair where pySigma produced no
query for either version (some older rules) counted as "same query". This script converts both
versions again and classifies each pair as same-query, different-query, no-query (pySigma
produced none for at least one version) or error.

Usage: exp_history_baseline.py <sigma_repo> <e10.json> <out.json> [--workers 4]
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import multiprocessing
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import exp_history  # noqa: E402


def classify(pair):
    old, new = pair
    texts = [exp_history._blob(oid).decode("utf-8", errors="replace") for oid in (old, new)]
    queries = [exp_history._queries(t) for t in texts]
    if any(isinstance(q, dict) and q.get("error") == "no query" for q in queries):
        outcome = "no-query"
    elif any(isinstance(q, dict) for q in queries):
        outcome = "error"
    else:
        outcome = "same-query" if queries[0] == queries[1] else "different-query"
    return f"{old}:{new}", outcome


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("e10")
    ap.add_argument("out")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    rows = json.load(open(args.e10))["rows"]
    pairs = [(r["old"], r["new"]) for r in rows if r.get("outcome") == "detection-changed"]
    with ProcessPoolExecutor(args.workers, mp_context=multiprocessing.get_context("spawn"),
                             initializer=exp_history._init, initargs=(args.repo,)) as pool:
        result = dict(pool.map(classify, pairs, chunksize=50))
    with open(args.out, "w") as stream:
        json.dump(result, stream)
    from collections import Counter
    print(len(result), dict(Counter(result.values())))


if __name__ == "__main__":
    main()
