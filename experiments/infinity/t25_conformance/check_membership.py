#!/usr/bin/env python3
"""E12 (T25 conformance): is every output of the REAL generator inside RuleProof's models?

For each output x of t25_gen.js, produced from input command c by the windows profile p:
  over_ii : x in tau+_p(c), the whole-language model used for ROBUST verdicts, scope (ii)
            (GlobalModel.of(p, None): any first token);
  over_i  : the same under scope (i) (GlobalModel.of(p, tool));
  exact   : x in tau_p(c) by the per-command model (ToolProfile.generates), which confirms
            EVADABLE witnesses.
tau+_p(c) is built once per (profile, c) and every output of c is tested against it. A miss of
over_ii is a counterexample to the modelling claim T25 (tau_p is a subset of tau+_p) and is
reported in full: the inputs are harmless or synthetic, and nothing is executed. Outputs whose
scenario uses a modifier the profile does not model (ToolProfile.skipped) are counted apart.
Failures of the model code (exceptions, out of domain) are counted and listed, never dropped.

  python check_membership.py --models MODELS --outputs 'DIR/outputs_*.jsonl' --out result.json
"""
import argparse
import glob
import json
import os
import resource
import signal
import sys
import time
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "src"))
from ruleproof import sfa, argfuscator as af, argfuscator_global as ag  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True)
    ap.add_argument("--outputs", required=True, help="glob of t25_gen.js output files")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-misses", type=int, default=2000)
    ap.add_argument("--misses-per-cell", type=int, default=10**9,
                    help="record at most this many misses per (tool, scenario, domain) cell (amendment A3)")
    ap.add_argument("--memory-gib", type=float, default=0)
    ap.add_argument("--no-exact", action="store_true")
    ap.add_argument("--original-timeout", type=int, default=600, help="seconds per original (all its outputs)")
    a = ap.parse_args()
    if a.memory_gib:
        m = int(a.memory_gib * 2**30)
        resource.setrlimit(resource.RLIMIT_AS, (m, m))
    models = af.load_models(a.models)
    groups = defaultdict(list)                     # (tool, pidx, original) -> [rec]
    n_in, tok_fail, gen_err = 0, 0, 0
    for fn in sorted(glob.glob(a.outputs)):
        for line in open(fn, encoding="utf-8"):
            r = json.loads(line)
            if r.get("error") == "tokenise failed":
                tok_fail += 1
                continue
            n_in += 1
            if r.get("error"):
                gen_err += 1
            groups[(r["tool"], r["profile_json_index"], r["original"])].append(r)
    C = Counter()
    by_scen = defaultdict(Counter)
    per_cell = Counter()
    misses, failures = [], []
    t0 = time.time()
    def _alarm(*_):
        raise TimeoutError("original budget exceeded")
    signal.signal(signal.SIGALRM, _alarm)
    for (tool, pidx, orig), recs in groups.items():
      signal.alarm(a.original_timeout)
      done = 0
      try:
          prof = next((p for p in models.get(tool, []) if p.index == pidx), None)
          if prof is None:
              C["no_profile"] += len(recs)
              failures.append({"tool": tool, "profile": pidx, "error": "profile not loaded"})
              continue
          skipped = {n for n, _ in prof.skipped()} if prof.skipped() else set()
          try:
              prof.check_domain(recs[0]["input"])
              dom = "in_domain"
          except af.OutOfDomain:
              dom = "out_of_domain"
          except Exception:                           # noqa: BLE001
              dom = "domain_check_error"
          C["originals_" + dom] += 1
          built = {}
          for scope, tl in (("over_ii", None), ("over_i", tool)):
              try:
                  built[scope] = ag.GlobalModel.of(prof, tl).image(sfa.literal(orig))
              except Exception as e:                  # noqa: BLE001  reported, not dropped
                  built[scope] = None
                  failures.append({"tool": tool, "original": orig, "scope": scope,
                                   "error": f"{type(e).__name__}: {e}"[:300]})
          for r in recs:
              x = r["variant"]
              uses_skipped = bool(skipped) and (r["scenario"] == "all" or r["scenario"] in skipped)
              key = "skipped_modifier" if uses_skipped and r["scenario"] in skipped else "modelled"
              C["outputs"] += 1
              done += 1
              C["unchanged"] += x == orig
              res = {}
              for scope in ("over_ii", "over_i"):
                  M = built[scope]
                  res[scope] = None if M is None else bool(M.accepts(x))
              if not a.no_exact:
                  try:
                      res["exact"] = bool(prof.generates(r["input"], x))
                  except af.OutOfDomain:
                      res["exact"] = "out_of_domain"
                  except Exception as e:              # noqa: BLE001
                      res["exact"] = f"error:{type(e).__name__}"
              for k, v in res.items():
                  C[f"{k}={v}"] += 1
                  C[f"{dom}:{k}={v}"] += 1
                  by_scen[f"{tool}::{r['scenario']}"][f"{k}={v}"] += 1
                  by_scen[f"{tool}::{r['scenario']}"][f"{dom}:{k}={v}"] += 1   # amendment A3
              if res["over_ii"] is False or res["over_i"] is False or res.get("exact") is False:
                  C[f"miss_{key}"] += 1
                  C[f"miss_{key}_{dom}"] += 1
                  cell = (tool, r["scenario"], dom)
                  per_cell[cell] += 1
                  if len(misses) < a.max_misses and per_cell[cell] <= a.misses_per_cell:   # amendment A3
                      misses.append({"tool": tool, "scenario": r["scenario"], "id": r["id"], "seed": r["seed"],
                                     "input": r["input"], "original": orig, "variant": x, "result": res,
                                     "uses_skipped_modifier": uses_skipped, "domain": dom, "trace": r.get("trace")})
      except (TimeoutError, MemoryError) as e:
        C["original_" + type(e).__name__] += 1
        C["outputs_not_checked"] += len(recs) - done
        failures.append({"tool": tool, "original": orig, "error": type(e).__name__, "outputs": len(recs)})
      finally:
        signal.alarm(0)
    out = {"inputs_tokenise_failed": tok_fail, "outputs_read": n_in, "generator_errors": gen_err,
           "originals": len(groups), "counts": dict(C), "seconds": round(time.time() - t0, 1),
           "by_tool_scenario": {k: dict(v) for k, v in sorted(by_scen.items())},
           "misses": misses, "failures": failures[:500], "n_failures": len(failures)}
    json.dump(out, open(a.out, "w"), indent=1, ensure_ascii=True)
    print(json.dumps({k: out[k] for k in ("outputs_read", "originals", "counts", "seconds", "n_failures")}))


if __name__ == "__main__":
    main()
