#!/usr/bin/env python3
"""F-ORD amendment A3: a v6 EVADABLE verdict on a shifty profile (where v6's semantics
over-approximates Sed after an expanding substitution) counts only if v4's exact semantics,
composed in the profile-file order, also generates the witness from its original. Otherwise the
verdict is reported as UNCONFIRMED.

  python a3_confirm_shifty.py --records FILE --models DIR > out.jsonl
"""
import argparse, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "src"))
import model_v6 as m6  # noqa: E402
m6.enable()
import model_v4 as m4  # noqa: E402
from ruleproof import argfuscator as af  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--models", required=True)
    a = ap.parse_args()
    af.set_enabled("all")
    models = af.load_models(a.models)
    for line in open(a.records, encoding="utf-8"):
        r = json.loads(line)
        if r.get("verdict") != "EVADABLE" or not r.get("shifty"):
            continue
        tool, pidx = r["key"][2], int(r["key"][3])
        prof = next(q for q in models[tool] if q.index == pidx)
        try:
            ok = bool(m4.closure4(prof, r["original"])[0].accepts(r["witness"]))
            out = "CONFIRMED" if ok else "UNCONFIRMED"
        except af.OutOfDomain:
            out = "UNCONFIRMED"
        print(json.dumps({"key": r["key"], "a3": out}), flush=True)


if __name__ == "__main__":
    main()
