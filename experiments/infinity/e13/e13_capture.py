#!/usr/bin/env python3
"""E13 step 1: re-run each EVADABLE unit's decision (frozen code) and capture the concrete
event of the EVADABLE result (UniversalResult.event; both decision paths), with CommandLine = original.

  python e13_capture.py --records V3_RECORDS --rules DIR --models DIR --out FILE \
      [--part K/M] [--timeout 240]

One output line per EVADABLE unit: key, recorded original/witness/mechanisms, the re-run's
original/witness, the captured event (CommandLine = original), status:
  CAPTURED    re-run EVADABLE with the same original and witness, event captured
  REDECIDED   re-run EVADABLE with a different pair (the re-run pair and its event are used)
  NO_EVENT    re-run not EVADABLE, timeout, error, or no event captured
Private output (R39). Frozen code is called, not modified.
"""
import argparse, hashlib, json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "experiments", "robustness"))
import exp_universal as eu  # noqa: E402
from ruleproof import universal as uv, argfuscator as af  # noqa: E402



def main():
    ap = argparse.ArgumentParser()
    for k in ("--records", "--rules", "--models", "--out"):
        ap.add_argument(k, required=True)
    ap.add_argument("--part", default="0/1")
    ap.add_argument("--timeout", type=int, default=240)
    a = ap.parse_args()
    K, M = map(int, a.part.split("/"))
    af.set_enabled("all")
    eu._load(a.models, a.rules, None)
    byname = {}
    for path, rules in eu.G["rules"].items():
        for r in rules:
            byname[(os.path.basename(path), r.title or "")] = r
    done = set()
    if os.path.exists(a.out):
        for l in open(a.out, encoding="utf-8"):
            try:
                done.add(json.dumps(json.loads(l)["key"]))
            except Exception:
                pass
    fh = open(a.out, "a", encoding="utf-8")
    n = 0
    for line in open(a.records, encoding="utf-8"):
        rec = json.loads(line)
        for p in rec.get("profiles", []):
            for dom in ("trimmed", "all"):
                d = p.get(dom) or {}
                if d.get("verdict") != "EVADABLE":
                    continue
                key = [rec["rule"], rec["title"], rec["tool"], int(p["profile"]), dom]
                ks = json.dumps(key)
                if int(hashlib.sha256(ks.encode()).hexdigest(), 16) % M != K or ks in done:
                    continue
                out = {"key": key, "rec_original": d["original"], "rec_witness": d["witness"],
                       "mechanisms": d.get("mechanisms")}
                t0 = time.time()
                rule = byname.get((rec["rule"], rec["title"]))
                prof = next((q for q in eu.G["models"].get(rec["tool"], []) if q.index == int(p["profile"])), None)
                if rule is None or prof is None:
                    out["status"] = "NO_EVENT"; out["why"] = "rule or profile not found"
                else:
                    res, err = eu._timed(a.timeout, lambda: uv.universal_robustness(rule, prof, rec["tool"], domain=dom))
                    if res is None or res.verdict != uv.EVADABLE:
                        out["status"] = "NO_EVENT"
                        out["why"] = err or (res.verdict if res else "none")
                    else:
                        ev = getattr(res, "event", None)
                        if ev is not None:
                            ev = dict(ev); ev[uv.rb.DEFAULT_TARGET] = res.original
                        if ev is None:
                            out["status"] = "NO_EVENT"; out["why"] = "event not captured"
                        else:
                            same = (res.original == d["original"] and res.witness == d["witness"])
                            out.update(status="CAPTURED" if same else "REDECIDED", original=res.original,
                                       witness=res.witness, event=ev,
                                       mechanisms_rerun=eu.mechanisms(res.trace or {"identity": True}) if hasattr(eu, "mechanisms") else None)
                out["seconds"] = round(time.time() - t0, 2)
                fh.write(json.dumps(out, ensure_ascii=True) + "\n"); fh.flush()
                n += 1
                if n % 20 == 0:
                    print(f"{n} units", flush=True)
    print(f"done {n}", flush=True)


if __name__ == "__main__":
    main()
