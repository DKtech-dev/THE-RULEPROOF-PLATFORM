"""E5 (G15): case-semantics sensitivity. See EXPERIMENT_REGISTRY.md, E5.

Re-decides v3 pairs under a one-to-one case model: the JavaScript case tables used by
RandomCase (and everywhere else in the model) are restricted to the mappings that yield exactly
one character; every multi-character mapping (U+00DF -> "SS", U+FB05 -> "ST", ...) is removed,
so those characters are treated as caseless. The tables are patched in memory before any
analysis runs; the frozen OMEGA modules are imported and called, not modified.

Removing behaviours shrinks the relation, so a pair that is ROBUST under the faithful model is
ROBUST under this one too; only EVADABLE, UNDETERMINED, TIMEOUT and ERROR pairs are re-decided
(``--all`` re-decides every pair as a check of that monotonicity).

    python exp_case_sensitivity.py --records <v3>/universal_records.jsonl \
        --rules <sigma>/rules/windows/process_creation --models <argfuscator>/models \
        --out <dir> --jobs 1 --timeout 240
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "experiments", "robustness"))
sys.path.insert(0, os.path.join(ROOT, "src"))

from ruleproof import sfa  # noqa: E402


def one_to_one_tables():
    """Patch sfa's JavaScript case tables in place: keep single-character mappings only."""
    t = sfa.js_tables()
    removed = {}
    for name in ("flip", "upper", "lower"):
        multi = [k for k, v in t[name].items() if len(v) != 1]
        removed[name] = len(multi)
        for k in multi:
            del t[name][k]
    inv = {}
    for k, v in t["flip"].items():
        inv.setdefault(v, []).append(k)
    t["flip_inv"] = inv
    sfa._FLIP_CACHE.clear()
    sfa._FLIP_KEYS = None
    return removed


def verdicts(rec):
    return [pr[d]["verdict"] for pr in rec.get("profiles", []) for d in ("all", "trimmed") if d in pr]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--timeout", type=int, default=240)
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args(argv)

    removed = one_to_one_tables()           # before anything builds a transducer
    import exp_universal as eu
    from exp_exact import mechanisms
    from exp_baselines import code_version
    from ruleproof import argfuscator as af, universal as uv

    af.set_enabled("all")
    eu._load(a.models, a.rules, None)
    recs = [json.loads(l) for l in open(a.records, encoding="utf-8")]
    todo, base = [], {}
    for r in recs:
        v = verdicts(r)
        if not a.all and v and all(x == "ROBUST" for x in v):
            continue
        path = next((p for p in eu.G["rules"] if os.path.basename(p) == r["rule"]), None)
        if path is None or r["tool"] not in eu.G["models"]:
            continue
        todo.append((path, r["title"], r["tool"], len(eu.G["models"][r["tool"]])))
        base[(r["rule"], r["title"], r["tool"])] = r

    def run_one(args):
        task, timeout = args
        path, title, tool = task[:3]
        rule = next(x for x in eu.G["rules"][path] if (x.title or "") == title)
        rec = {"rule": os.path.basename(path), "title": title, "tool": tool, "profiles": []}
        t0 = time.time()
        for p in eu.G["models"][tool]:
            pr = {"profile": p.index}
            for dom in uv.DOMAINS:
                res, err = eu._timed(timeout, lambda: uv.universal_robustness(rule, p, tool, domain=dom))
                if res is None:
                    pr[dom] = {"verdict": "TIMEOUT" if err == "timeout" else "ERROR", "reason": err}
                    continue
                d = {"verdict": res.verdict, "reason": res.reason, "seconds": res.seconds}
                if res.verdict == uv.EVADABLE:
                    d["replay"] = eu._replay(p, res)
                    d["mechanisms"] = mechanisms(res.trace or {"identity": True})
                pr[dom] = d
            rec["profiles"].append(pr)
        rec["seconds"] = round(time.time() - t0, 2)
        return rec

    eu._run = run_one
    os.makedirs(a.out, exist_ok=True)
    ver = code_version()
    print(f"{len(todo)} pairs to re-decide; removed multi-character mappings: {removed}", flush=True)
    out = os.path.join(a.out, "case_sensitivity_records.jsonl")
    from resume_universal import read_records
    old, bad = read_records(out)
    done = {(r["rule"], r["title"], r["tool"]) for r in old}
    if bad:
        with open(out, "w", encoding="utf-8") as fh:
            for r in old:
                fh.write(json.dumps(r, ensure_ascii=True) + "\n")
    todo = [t for t in todo if (os.path.basename(t[0]), t[1], t[2]) not in done]
    print(f"resume: {len(done)} done before, {len(todo)} to run", flush=True)
    with open(out, "a", encoding="utf-8") as fh:
        for i, rec in enumerate(eu._schedule(todo, a.timeout, a.jobs), 1):
            b = base.get((rec["rule"], rec["title"], rec["tool"]))
            rec["faithful_verdicts"] = verdicts(b) if b else None
            rec["one_to_one_verdicts"] = verdicts(rec)
            rec["code_version"] = ver
            rec["removed_mappings"] = removed
            fh.write(json.dumps(rec, ensure_ascii=True) + "\n")
            fh.flush()
            if i % 10 == 0:
                print(f"  {i}/{len(todo)}", flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
