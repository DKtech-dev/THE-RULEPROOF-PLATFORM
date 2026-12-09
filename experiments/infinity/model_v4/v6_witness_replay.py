#!/usr/bin/env python3
"""F-ORD item 3 (amendment A1): replay every recorded EVADABLE witness under model v6 (the
profile-file order, the UI's default) with its exact per-command semantics.

Outcome per (unit, domain): DEFAULT_ORDER (v6 generates the witness from its original),
NOT_IN_DEFAULT_ORDER (v6 does not; the unit is re-decided under v6 on runners),
OUT_OF_DOMAIN (the original is outside D4'), ERROR. On the four shifty profiles v6's semantics
is an over-approximation, so there a DEFAULT_ORDER outcome is reported apart (SHIFTY).

  python v6_witness_replay.py --records UNIVERSAL_RECORDS --models DIR --out FILE [--timeout 600]
"""
import argparse, collections, json, os, signal, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import model_v6 as m6  # noqa: E402
m6.enable()
import model_v5 as m5  # noqa: E402
from ruleproof import argfuscator as af  # noqa: E402


class _TO(BaseException):
    pass


def main():
    ap = argparse.ArgumentParser()
    for k in ("--records", "--models", "--out"):
        ap.add_argument(k, required=True)
    ap.add_argument("--timeout", type=int, default=600)
    a = ap.parse_args()
    af.set_enabled("all")
    models = af.load_models(a.models)
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(_TO()))
    agg = collections.Counter()
    with open(a.out, "w", encoding="utf-8") as fh:
        for line in open(a.records, encoding="utf-8"):
            r = json.loads(line)
            for p in r.get("profiles", []):
                for dom in ("trimmed", "all"):
                    d = p.get(dom) or {}
                    if d.get("verdict") != "EVADABLE":
                        continue
                    key = [r["rule"], r["title"], r["tool"], int(p["profile"]), dom]
                    rec = {"key": key}
                    t0 = time.time()
                    signal.alarm(a.timeout)
                    try:
                        prof = next(q for q in models[r["tool"]] if q.index == int(p["profile"]))
                        c, x = d["original"], d["witness"]
                        if not m5.in_domain5(c):
                            rec["outcome"] = "OUT_OF_DOMAIN"
                        elif m6.generates6(prof, c, x):
                            rec["outcome"] = "SHIFTY" if m5.shifty(prof) else "DEFAULT_ORDER"
                        else:
                            rec["outcome"] = "NOT_IN_DEFAULT_ORDER"
                    except _TO:
                        rec["outcome"] = "ERROR"; rec["error"] = "timeout"
                    except Exception as e:  # noqa: BLE001
                        rec["outcome"] = "ERROR"; rec["error"] = f"{type(e).__name__}: {e}"[:300]
                    finally:
                        signal.alarm(0)
                    rec["seconds"] = round(time.time() - t0, 2)
                    agg[(dom, rec["outcome"])] += 1
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n"); fh.flush()
    for k, v in sorted(agg.items()):
        print(k, v)


if __name__ == "__main__":
    main()
