#!/usr/bin/env python3
"""E2-v4 (registry): least repairs under model v4, scope (ii), as a census.

exp_certify_v4.py (v4 chain, scope (ii), v4 per-command semantics) with one change: the
least-mode plan is every TRIMMED unit whose rule has a CommandLine atom (L29), whatever its v3
verdict, instead of the EVADABLE units only. Optional split into parts by the parity of
SHA-256("E2-v4/part/v1/" + json.dumps(key)) (env E2V4_PART="K/M").

  python exp_certify_v4_census.py --mode least --records R --rules DIR --models DIR \
      --out DIR --domain trimmed --closure --timeout 900
"""
import hashlib, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import exp_certify_v4  # noqa: E402,F401  (applies the v4 patches and scope (ii))
import exp_certify_scope2 as s2  # noqa: E402
from stratify_l29 import has_cmdline_atom  # noqa: E402

xc = s2.xc


def _arg(name):
    a = sys.argv
    return a[a.index(name) + 1] if name in a else None


def plan_census(records_path, mode):
    if mode != "least":
        raise SystemExit("census wrapper: least mode only")
    rules = _arg("--rules")
    K, M = map(int, os.environ.get("E2V4_PART", "0/1").split("/"))
    out, cl = [], {}
    for line in open(records_path, encoding="utf-8"):
        r = json.loads(line)
        if r["rule"] not in cl:
            cl[r["rule"]] = has_cmdline_atom(os.path.join(rules, r["rule"]))
        if not cl[r["rule"]]:
            continue
        hy = (r.get("hardening") or {}).get("yaml")
        for pr in r.get("profiles", []):
            key = [r["rule"], r["title"], r["tool"], pr["profile"], "trimmed"]
            if int(hashlib.sha256(("E2-v4/part/v1/" + json.dumps(key)).encode()).hexdigest(), 16) % M != K:
                continue
            d = pr.get("trimmed") or {}
            out.append(((r["rule"], r["title"]), r["tool"], pr["profile"], "trimmed", hy,
                        (len(pr.get("modelled", [])), d.get("seconds") or 0)))
    return out


xc.plan = plan_census

if __name__ == "__main__":
    xc.main(sys.argv[1:])
