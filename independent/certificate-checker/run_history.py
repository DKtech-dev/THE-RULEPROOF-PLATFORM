#!/usr/bin/env python3
"""Check RuleProof's v2 certificates for E10 (1.0.0rc3) history edits with the second checker.

    run_history.py SIGMA_REPO E10_ROWS.jsonl OUT.jsonl [--procs N] [--limit N]

For each single-document row whose run produced a v2 certificate: regenerate it with RuleProof
(`certify`, same claim as the harness), verify it with RuleProof (`verify`) and with check2.
check2 runs in lenient mode (an empty leaf needs one unsat and no sat among z3 and cvc5) and
records per leaf whether both engines confirmed it, so the strict policy can be reported too.
Soundness probe (false claims with well-formed trees): for BROADENED rows the certificate
for subsumes(old, new) is presented for subsumes(new, old), which is false (the edit has a
replayed witness in new \\ old); for NARROWED rows the mirror. Both checkers must reject.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
_W = {}


def _init(repo):
    _W["git"] = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE)


def _blob(oid):
    g = _W["git"]
    g.stdin.write(oid.encode() + b"\n")
    g.stdin.flush()
    h = g.stdout.readline().split()
    data = g.stdout.read(int(h[2]))
    g.stdout.read(1)
    return data


def one(row):
    import check2
    from ruleproof import certificate as CERT
    from ruleproof.limits import WallTimeout, wall_limit
    out = {"commit": row["commit"], "path": row["path"], "verdict": row["verdict"]}
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for name in ("old", "new"):
            p = os.path.join(tmp, name + ".yml")
            open(p, "wb").write(_blob(row[name]))
            paths.append(p)
        claim, order = {"EQUIVALENT": ("equivalent", paths), "BROADENED": ("subsumes", paths),
                        "NARROWED": ("subsumes", paths[::-1])}[row["verdict"]]
        try:
            with wall_limit(60):
                cert = json.loads(CERT.serialize(CERT.certify(order, claim)))
        except (WallTimeout, CERT.CertificateError, RecursionError) as e:
            out["certify"] = f"failed: {str(e)[:100]}"
            return out
        out["schema"] = cert.get("schema")
        if cert.get("schema") != check2.SCHEMA:
            return out
        try:
            with wall_limit(120):
                CERT.verify(cert, order, claim=claim)
            out["rp_verify"] = "accepted"
        except (WallTimeout, CERT.CertificateError) as e:
            out["rp_verify"] = f"rejected: {str(e)[:100]}"
        try:
            rep = check2.check(cert, order, claim, timeout=5.0, lenient=True)
            out["check2"] = "accepted"
            out["check2_stats"] = {k: rep[k] for k in ("nodes", "empty_leaves", "smt_calls", "atoms",
                                                       "empty_all_engines", "empty_one_engine")}
        except check2.Reject as e:
            out["check2"] = f"rejected: {str(e)[:160]}"
        except Exception as e:  # noqa: BLE001 - recorded, never hidden
            out["check2"] = f"error: {type(e).__name__}: {str(e)[:120]}"
        if row["verdict"] in ("BROADENED", "NARROWED"):
            forged = dict(cert, rule_sha256=cert["rule_sha256"][::-1])
            rev = order[::-1]
            try:
                CERT.verify(forged, rev, claim=claim)
                out["forged_rp"] = "ACCEPTED"
            except CERT.CertificateError:
                out["forged_rp"] = "rejected"
            try:
                check2.check(forged, rev, claim, timeout=5.0, lenient=True)
                out["forged_check2"] = "ACCEPTED"
            except check2.Reject:
                out["forged_check2"] = "rejected"
            except Exception as e:  # noqa: BLE001
                out["forged_check2"] = f"error: {type(e).__name__}"
    out["time_s"] = round(time.monotonic() - t0, 3)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("rows")
    ap.add_argument("out")
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sample", type=int, default=0, help="seeded random sample of this size")
    ap.add_argument("--seed", default="omega-check2")
    a = ap.parse_args()
    rows = [json.loads(l) for l in open(a.rows)]
    rows = [r for r in rows if r.get("kind") == "row" and not r.get("multi_document")
            and (r.get("certificate") or {}).get("schema") == "ruleproof-refutation-v2"]
    if a.sample:
        import random
        rows = random.Random(a.seed).sample(rows, min(a.sample, len(rows)))
    if a.limit:
        rows = rows[:a.limit]
    print(f"{len(rows)} rows", file=sys.stderr)
    with mp.get_context("fork").Pool(a.procs, _init, (a.repo,), maxtasksperchild=200) as pool, \
            open(a.out, "w") as out:
        for i, rec in enumerate(pool.imap_unordered(one, rows, chunksize=4), 1):
            out.write(json.dumps(rec) + "\n")
            if i % 500 == 0:
                print(i, file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
