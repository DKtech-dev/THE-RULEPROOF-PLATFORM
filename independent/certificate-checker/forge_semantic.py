#!/usr/bin/env python3
"""Semantic forgeries for both certificate checkers (answers review 1, M6).

    forge_semantic.py SIGMA_REPO E10_ROWS.jsonl OUT.json [--sample N] [--seed S] [--procs P]

For BROADENED and NARROWED edits, RuleProof certifies the true claim subsumes(X, Y). The forgery
keeps that proof tree, the atom count, the rule digests and the rule order, and only changes the
claim to `equivalent`, which is false (the edit has a replayed witness on the other side). The
structure is valid, so a checker can reject it only by evaluating the leaves. Both checkers must
reject every forgery; any acceptance would be a soundness failure and is reported.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
_W = {}


def _init(repo):
    _W["git"] = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE)


def _blob(oid):
    g = _W["git"]
    g.stdin.write(oid.encode() + b"\n")
    g.stdin.flush()
    h = g.stdout.readline().split()
    d = g.stdout.read(int(h[2]))
    g.stdout.read(1)
    return d


def one(row):
    import check2
    from ruleproof import certificate as CERT
    from ruleproof.limits import WallTimeout, wall_limit
    out = {"commit": row["commit"], "path": row["path"], "verdict": row["verdict"]}
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for name in ("old", "new"):
            p = os.path.join(tmp, name + ".yml")
            open(p, "wb").write(_blob(row[name]))
            paths.append(p)
        order = paths if row["verdict"] == "BROADENED" else paths[::-1]
        try:
            with wall_limit(60):
                cert = json.loads(CERT.serialize(CERT.certify(order, "subsumes")))
        except (WallTimeout, CERT.CertificateError, RecursionError) as e:
            out["skip"] = f"not certified: {str(e)[:80]}"
            return out
        if cert.get("schema") != check2.SCHEMA:
            out["skip"] = "v1 certificate"
            return out
        forgeries = {"claim-equivalent": dict(cert, claim="equivalent")}
        for name, forged in forgeries.items():
            claim = forged["claim"]
            try:
                with wall_limit(120):
                    CERT.verify(forged, order, claim=claim)
                rp = "ACCEPTED"
            except (CERT.CertificateError, WallTimeout) as e:
                rp = "rejected" if not isinstance(e, WallTimeout) else "timeout"
            try:
                check2.check(forged, order, claim, timeout=5.0, lenient=True)
                c2 = "ACCEPTED"
            except check2.Reject:
                c2 = "rejected"
            except Exception as e:  # noqa: BLE001
                c2 = f"error {type(e).__name__}"
            out[name] = {"ruleproof": rp, "checker2": c2}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("rows")
    ap.add_argument("out")
    ap.add_argument("--sample", type=int, default=500)
    ap.add_argument("--seed", default="omega-forge")
    ap.add_argument("--procs", type=int, default=4)
    a = ap.parse_args()
    rows = [r for r in map(json.loads, open(a.rows)) if r.get("kind") == "row" and not r.get("multi_document")
            and r.get("verdict") in ("BROADENED", "NARROWED")
            and (r.get("certificate") or {}).get("schema") == "ruleproof-refutation-v2"]
    rows = random.Random(a.seed).sample(rows, min(a.sample, len(rows)))
    with mp.get_context("fork").Pool(a.procs, _init, (a.repo,), maxtasksperchild=100) as pool:
        res = list(pool.imap_unordered(one, rows, chunksize=4))
    summary = {}
    for kind in ("claim-equivalent",):
        for who in ("ruleproof", "checker2"):
            c = {}
            for r in res:
                if kind in r:
                    c[r[kind][who]] = c.get(r[kind][who], 0) + 1
            summary[f"{kind} / {who}"] = c
    summary["skipped"] = sum(1 for r in res if "skip" in r)
    json.dump({"summary": summary, "rows": res}, open(a.out, "w"), indent=1)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
