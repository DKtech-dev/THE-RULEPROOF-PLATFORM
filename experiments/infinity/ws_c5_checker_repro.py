"""WS-C5: reproduce E2 CHECKER_ERROR outcomes (account C). New wrapper; frozen code unchanged.

Two steps, run separately so that each can be given its own memory limit:

  gen    Rebuild the least certificate of one E2 unit's group exactly as exp_certify.task_least
         does (same frozen code, same RLIMIT_AS as an E2 worker, 5 GiB), write it to --cert, and
         compare its SHA-256 with the one A's run stored in the saved least repair
         (scratch/out/least_v3/saved/<name>_<group>.pkl.gz, field 'sha256'). Equal hashes mean
         the checker is given byte-for-byte the certificate that failed in A's run.
         certify.check is replaced, in this process only, by a function that writes the text
         and stops the task; nothing else of task_least runs.

  check  Run pcc/pcc-check on --cert under RLIMIT_AS = --as-gib (0: unlimited) and RLIMIT_STACK
         unlimited (as certify._big_stack does), and report exit status, stdout/stderr tail,
         wall time and peak RSS (getrusage of the child).

  python ws_c5_checker_repro.py gen --rules DIR --models DIR --records V3.jsonl \
      --key RULE TITLE TOOL PIDX DOMAIN --group 0 --saved SAVED_DIR --cert OUT.pcc
  python ws_c5_checker_repro.py check --cert OUT.pcc --as-gib 5
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import pickle
import resource
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)

GIB = 1024 ** 3


class _Stop(BaseException):
    pass


def gen(a):
    import certify
    import exp_certify as xc
    resource.setrlimit(resource.RLIMIT_AS, (xc.MEMORY, xc.MEMORY))
    xc.load(a.rules, a.models)
    rule, title, tool, pidx, domain = a.key
    pidx = int(pidx)
    hy = None
    for line in open(a.records, encoding="utf-8"):
        r = json.loads(line)
        if r["rule"] == rule and r["title"] == title and r["tool"] == tool:
            hy = (r.get("hardening") or {}).get("yaml")
            break
    seen = {"n": -1}
    info = {}

    def fake_check(text):
        seen["n"] += 1
        if seen["n"] != a.group:
            return "SKIPPED_BY_REPRO", 0.0
        h = hashlib.sha256(text.encode()).hexdigest()
        with open(a.cert, "w") as fh:
            fh.write(text)
        info.update(sha256=h, bytes=len(text))
        raise _Stop()

    certify.check = fake_check
    t0 = time.time()
    try:
        xc.task_least((rule, title), tool, pidx, domain, 10 ** 6, hy)
    except _Stop:
        pass
    info["gen_s"] = round(time.time() - t0, 1)
    info["peak_rss_mb_self"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    name = hashlib.sha1(json.dumps([rule, title, tool, pidx, domain]).encode()).hexdigest()[:16]
    saved = os.path.join(a.saved, f"{name}_{a.group}.pkl.gz")
    if os.path.exists(saved):
        sys.path.insert(0, os.path.join(ROOT, "src"))
        obj = pickle.load(gzip.open(saved))
        info["saved_sha256"] = obj.get("sha256")
        info["saved_outcome"] = obj.get("outcome")
        info["sha256_equal"] = obj.get("sha256") == info.get("sha256")
    else:
        info["saved"] = "missing"
    print(json.dumps(info))


def check(a):
    lim = int(a.as_gib * GIB) if a.as_gib else resource.RLIM_INFINITY

    def pre():
        resource.setrlimit(resource.RLIMIT_AS, (lim, lim))
        resource.setrlimit(resource.RLIMIT_STACK, (resource.RLIM_INFINITY, resource.RLIM_INFINITY))

    t0 = time.time()
    p = subprocess.Popen([os.path.join(ROOT, "pcc", "pcc-check"), a.cert], stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, preexec_fn=pre)
    out, err = p.communicate()
    dt = time.time() - t0
    ru = resource.getrusage(resource.RUSAGE_CHILDREN)
    print(json.dumps({"as_gib": a.as_gib or "unlimited", "exit": p.returncode,
                      "stdout": out.strip()[-200:], "stderr": err.strip()[-200:],
                      "wall_s": round(dt, 1), "peak_rss_mb": ru.ru_maxrss // 1024,
                      "cert_bytes": os.path.getsize(a.cert)}))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen")
    g.add_argument("--rules", required=True)
    g.add_argument("--models", required=True)
    g.add_argument("--records", required=True)
    g.add_argument("--key", nargs=5, required=True)
    g.add_argument("--group", type=int, default=0)
    g.add_argument("--saved", required=True)
    g.add_argument("--cert", required=True)
    c = sub.add_parser("check")
    c.add_argument("--cert", required=True)
    c.add_argument("--as-gib", type=float, default=5)
    a = ap.parse_args()
    gen(a) if a.cmd == "gen" else check(a)


if __name__ == "__main__":
    main()
