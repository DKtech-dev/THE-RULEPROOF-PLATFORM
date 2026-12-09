#!/usr/bin/env python3
"""E13 amendment A1 (registry): check the rerun of the 105 all-domain units whose original
differs from its JavaScript trim, now generated from trim(original).

  python e13_a1_check.py --capture capture.jsonl --outputs a1/e13_outputs.jsonl \
      --rules DIR --models DIR --out a1_records.jsonl [--json a1_summary.json]

Per unit: REALISED / NOT_FOUND and EXACT_HIT as in e13_check.py. For EVERY distinct evading
output x, `generates` is asked under model v3 and model v4, for the original c and for
trim(c), with a 30 s alarm each. An output in none of the four is a T25 miss on a D4
original. Records are private (R39); aggregates only on stdout.
"""
import argparse, collections, hashlib, json, os, signal, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..")
for p in ("src", "experiments/robustness", "experiments/infinity", "experiments/infinity/model_v4"):
    sys.path.insert(0, os.path.join(ROOT, p))

WS = set("\t\n\x0b\x0c\r \xa0           "
         "     　﻿")


def jstrim(s):
    i, j = 0, len(s)
    while i < j and s[i] in WS:
        i += 1
    while j > i and s[j - 1] in WS:
        j -= 1
    return s[i:j]


def uid(key):
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()[:16]


class _TO(BaseException):
    pass


def main():
    ap = argparse.ArgumentParser()
    for k in ("capture", "outputs", "rules", "models", "out"):
        ap.add_argument("--" + k, required=True)
    ap.add_argument("--json")
    a = ap.parse_args()
    from ruleproof import argfuscator as af, matcher
    import exp_universal as eu
    import model_v4 as m4
    af.set_enabled("all")
    eu._load(a.models, a.rules, None)
    byname = {(os.path.basename(p), r.title or ""): r for p, rs in eu.G["rules"].items() for r in rs}
    cap = {uid(json.loads(l)["key"]): json.loads(l) for l in open(a.capture, encoding="utf-8")}
    outs = collections.defaultdict(dict)
    for l in open(a.outputs, encoding="utf-8"):
        o = json.loads(l)
        outs[o["uid"]][o["scenario"]] = o
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(_TO()))

    def ask(f, *args):
        signal.alarm(30)
        try:
            return bool(f(*args))
        except _TO:
            return "timeout"
        except Exception:
            return "error"
        finally:
            signal.alarm(0)

    agg = collections.Counter()
    with open(a.out, "w", encoding="utf-8") as fh:
        for u in sorted(outs):
            c = cap[u]
            key = c["key"]
            rule = byname[(key[0], key[1])]
            prof = next(q for q in eu.G["models"][key[2]] if q.index == key[3])
            orig, trim = c["original"], jstrim(c["original"])
            per, exact, ev = {}, False, set()
            for sc in ("S1", "S2"):
                o = outs[u].get(sc) or {"distinct": {}, "n": 0, "errors": 0}
                ne, de = 0, 0
                for x, cnt in o["distinct"].items():
                    exact |= x == c["witness"]
                    e2 = dict(c["event"]); e2["CommandLine"] = x
                    try:
                        miss = matcher.evaluate(rule.doc, e2) is False
                    except Exception:
                        miss = False
                    if miss:
                        ne += cnt; de += 1; ev.add(x)
                per[sc] = {"n": o["n"], "errors": o["errors"], "distinct": len(o["distinct"]),
                           "evading_draws": ne, "evading_distinct": de}
            gen = collections.Counter()
            outside = []
            for x in sorted(ev):
                r = {"v3_orig": ask(prof.generates, orig, x), "v4_orig": ask(m4.generates4, prof, orig, x)}
                if r["v3_orig"] is not True or r["v4_orig"] is not True:
                    r["v3_trim"] = ask(prof.generates, trim, x)
                    r["v4_trim"] = ask(m4.generates4, prof, trim, x)
                for k, v in r.items():
                    gen[f"{k}={v}"] += 1
                if not any(v is True for v in r.values()):
                    outside.append(x)
                    gen["OUTSIDE_all_four"] += 1
                if r["v4_orig"] is not True and r.get("v4_trim") is not True:
                    gen["OUTSIDE_v4"] += 1
            real = any(per[s]["evading_draws"] for s in per)
            rec = {"key": key, "outcome": "REALISED" if real else "NOT_FOUND", "exact_hit": exact,
                   "scenarios": per, "evading_distinct": len(ev), "generates": dict(gen),
                   "outside_outputs": outside[:20]}
            fh.write(json.dumps(rec) + "\n"); fh.flush()
            agg["units"] += 1
            agg["outcome:" + rec["outcome"]] += 1
            agg["exact_hit"] += exact
            agg.update({"gen:" + k: v for k, v in gen.items()})
            agg["units_with_outside_v4"] += gen["OUTSIDE_v4"] > 0
            print(agg["units"], key[2], key[3], rec["outcome"], dict(gen), flush=True, file=sys.stderr)
    res = dict(sorted(agg.items()))
    print(json.dumps(res, indent=1))
    if a.json:
        json.dump(res, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
