"""Audit A1: re-decide v3 E0 units with the current code, under the same scope and budget.

Why: v3 E0 records carry no code version. The full run started at 08:36:06 UTC. The commit
with the R2-3 fix to `sfa.py` (d9ade17) is timestamped 08:36:54, 48 s later. Its working-tree
contents were very probably in place at the start, but nothing records it. The decision modules
are byte-identical from d9ade17 to HEAD (`git diff`). So re-deciding the units with HEAD shows
whether the recorded verdicts are reproducible with the R2-3 fix in place.

By default every ROBUST unit (both domains) is re-decided with `tool` as recorded (scope (i)),
240 s per unit, as in E0. EVADABLE verdicts are excluded: each was confirmed by replaying its
witness through the generator model, which does not depend on the decision code.

  python audit_e0_redecide.py --records <v3 universal_records.jsonl> --rules DIR --models DIR \
      --out DIR [--verdict ROBUST] [--timeout 240]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "robustness"))

import exp_certify as xc  # noqa: E402
from ruleproof import universal as uv  # noqa: E402


def task(key, tool, pidx, domain, timeout):
    rule = xc.G["rules"][key]
    profile = xc._profile(tool, pidx)
    t0 = time.time()
    r = uv.universal_robustness(rule, profile, tool, domain=domain)
    return {"verdict": r.verdict, "reason": getattr(r, "reason", None),
            "seconds": round(time.time() - t0, 2)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--verdict", default="ROBUST")
    ap.add_argument("--timeout", type=int, default=240)
    a = ap.parse_args(argv)
    xc.load(a.rules, a.models)
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, "redecide_records.jsonl")
    done = set()
    if os.path.exists(path):
        done = {tuple(json.loads(l)["key"]) for l in open(path, encoding="utf-8")}
    todo = []
    for line in open(a.records, encoding="utf-8"):
        r = json.loads(line)
        for p in r["profiles"]:
            for dom in ("trimmed", "all"):
                if (p.get(dom) or {}).get("verdict") == a.verdict:
                    todo.append(((r["rule"], r["title"]), r["tool"], int(p["profile"]), dom))
    version = xc.code_version()
    with open(path, "a", encoding="utf-8") as fh:
        for i, (key, tool, pidx, dom) in enumerate(todo):
            k = [key[0], key[1], tool, pidx, dom]
            if tuple(k) in done:
                continue
            res = (xc.run_one(task, (key, tool, pidx, dom, a.timeout), a.timeout)
                   if key in xc.G["rules"] else {"error": "rule not compiled"})
            res.update(key=k, recorded=a.verdict, code_version=version,
                       same=(res.get("verdict") == a.verdict))
            fh.write(json.dumps(res) + "\n")
            fh.flush()
            print(f"{i + 1}/{len(todo)} {tool} p{pidx} {dom} {res.get('verdict') or res.get('error')}",
                  flush=True)


if __name__ == "__main__":
    main()
