"""E10: sensitivity of ROBUST verdicts to the first-token domain restriction of τ⁺ (finding R6-1).

`argfuscator_global.type_ok(profile, tool)` restricts τ⁺_p to command lines whose first token
invokes the tool by its own basename (optionally with a directory, quotes and `.exe`).
ArgFuscator's generator has no such restriction: it obfuscates whatever command line it is
given, including one whose first token is a renamed copy of the binary. The v3 cross-check found
1,987 replay-confirmed contradictions of ROBUST verdicts. All of them are on command lines whose
first token is not the tool's basename (rules that detect renamed binaries, among others).

This experiment re-decides every ROBUST (rule, tool, profile, domain) verdict of v3 E0 with the
first token unrestricted (`universal_robustness(..., tool=None)`), under the same code and
budget. Outcomes per unit:
- STILL_ROBUST;
- FLIPPED_EVADABLE (the verdict depended on the restriction);
- UNDETERMINED / TIMEOUT / ERROR.

  python exp_first_token.py --records <v3 universal_records.jsonl> --rules DIR --models DIR \
      --out DIR [--timeout 240] [--limit N]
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
    r = uv.universal_robustness(rule, profile, None, domain=domain)
    return {"verdict": r.verdict, "reason": getattr(r, "reason", None),
            "seconds": round(time.time() - t0, 2)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=int, default=240)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args(argv)
    xc.load(a.rules, a.models)
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, "first_token_records.jsonl")
    done = set()
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            done.add(tuple(json.loads(line)["key"]))
    todo = []
    for line in open(a.records, encoding="utf-8"):
        r = json.loads(line)
        for p in r.get("profiles", []):
            for dom in ("trimmed", "all"):
                if (p.get(dom) or {}).get("verdict") == "ROBUST":
                    todo.append(((r["rule"], r["title"]), r["tool"], int(p["profile"]), dom))
    if a.limit:
        todo = todo[:a.limit]
    version = xc.code_version()
    with open(path, "a", encoding="utf-8") as fh:
        for i, (key, tool, pidx, dom) in enumerate(todo):
            k = [key[0], key[1], tool, pidx, dom]
            if tuple(k) in done:
                continue
            if key not in xc.G["rules"]:
                res = {"error": "rule not compiled"}
            else:
                res = xc.run_one(task, (key, tool, pidx, dom, a.timeout), a.timeout)
            v = res.get("verdict")
            res["outcome"] = ("STILL_ROBUST" if v == "ROBUST" else
                              "FLIPPED_EVADABLE" if v == "EVADABLE" else
                              (v or res.get("error") or "ERROR"))
            res["key"] = k
            res["code_version"] = version
            fh.write(json.dumps(res) + "\n")
            fh.flush()
            print(f"{i + 1}/{len(todo)} {tool} p{pidx} {dom} {res['outcome']}", flush=True)


if __name__ == "__main__":
    main()
