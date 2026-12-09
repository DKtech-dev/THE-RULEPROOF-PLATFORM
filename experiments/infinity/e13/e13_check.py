#!/usr/bin/env python3
"""E13 steps 2 and 3 (registry E13).

  prep:  python e13_check.py prep  --capture capture.jsonl --models DIR --out inputs.jsonl [--n 500]
  check: python e13_check.py check --capture capture.jsonl --outputs e13_outputs.jsonl \
             --rules DIR --models DIR --out e13_records.jsonl [--json summary.json]

check: an output x evades if RuleProof's matcher returns False on the captured event with
CommandLine := x (a matcher error counts as not evading). Per unit: REALISED (some evading
output in S1 or S2), EXACT_HIT (some output equals the witness), NOT_FOUND (inconclusive).
For up to 5 evading outputs per unit, the exact semantics' `generates(original, x)` is asked
(False = an output of the real generator outside RuleProof's exact semantics, a T25 miss).
Aggregates only on stdout; records are private (R39).
"""
import argparse, collections, hashlib, json, math, os, signal, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "experiments", "robustness"))
sys.path.insert(0, os.path.join(HERE, ".."))


def uid(key):
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()[:16]


def prep(a):
    files = {fn[:-5].lower(): fn for fn in os.listdir(a.models) if fn.endswith(".json")}
    n = 0
    with open(a.out, "w", encoding="utf-8") as fh:
        for l in open(a.capture, encoding="utf-8"):
            r = json.loads(l)
            if r["status"] not in ("CAPTURED", "REDECIDED"):
                continue
            mech = r.get("mechanisms_rerun") if r["status"] == "REDECIDED" else r.get("mechanisms")
            fh.write(json.dumps({"uid": uid(r["key"]), "model": files[r["key"][2]],
                                 "profile_json_index": r["key"][3], "command": r["original"],
                                 "mechanisms": mech or [], "n": a.n}, ensure_ascii=True) + "\n")
            n += 1
    print(f"{n} units -> {a.out}")


def cp(k, n, alpha=0.05):
    from statistics import NormalDist  # noqa: F401  (exact beta quantiles below)
    def beta_ppf(q, x, y):
        lo, hi = 0.0, 1.0
        for _ in range(100):
            mid = (lo + hi) / 2
            if _betainc(x, y, mid) < q:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2
    lo = 0.0 if k == 0 else beta_ppf(alpha / 2, k, n - k + 1)
    hi = 1.0 if k == n else beta_ppf(1 - alpha / 2, k + 1, n - k)
    return lo, hi


def _betainc(a, b, x):
    # regularised incomplete beta via continued fraction (Numerical Recipes)
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(math.log(x) * a + math.log(1 - x) * b + lbeta)
    if x > (a + 1) / (a + b + 2):
        return 1.0 - _betainc(b, a, 1 - x)
    f, c, d = 1.0, 1.0, 0.0
    for i in range(0, 400):
        m = i // 2
        if i == 0:
            num = 1.0
        elif i % 2 == 0:
            num = (m * (b - m) * x) / ((a + 2 * m - 1) * (a + 2 * m))
        else:
            num = -((a + m) * (a + b + m) * x) / ((a + 2 * m) * (a + 2 * m + 1))
        d = 1.0 + num * d
        d = 1.0 / (d if abs(d) > 1e-30 else 1e-30)
        c = 1.0 + num / (c if abs(c) > 1e-30 else 1e-30)
        f *= c * d
        if abs(1.0 - c * d) < 1e-12:
            break
    return front * (f - 1.0) / a


class _TO(BaseException):
    pass


def check(a):
    from ruleproof import argfuscator as af, matcher
    import exp_universal as eu
    from stratify_l29 import has_cmdline_atom
    af.set_enabled("all")
    eu._load(a.models, a.rules, None)
    byname = {(os.path.basename(p), r.title or ""): r for p, rs in eu.G["rules"].items() for r in rs}
    cap = {uid(json.loads(l)["key"]): json.loads(l) for l in open(a.capture, encoding="utf-8")}
    outs = collections.defaultdict(dict)
    for l in open(a.outputs, encoding="utf-8"):
        o = json.loads(l)
        outs[o["uid"]][o["scenario"]] = o
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(_TO()))
    agg = collections.Counter()
    by = collections.defaultdict(collections.Counter)
    rules_real = collections.defaultdict(set)
    recs = []
    for u, c in cap.items():
        key = c["key"]
        rec = {"key": key, "capture": c["status"]}
        if c["status"] not in ("CAPTURED", "REDECIDED") or u not in outs:
            rec["outcome"] = "NO_EVENT" if c["status"] == "NO_EVENT" else "NOT_GENERATED"
        else:
            rule = byname[(key[0], key[1])]
            prof = next(q for q in eu.G["models"][key[2]] if q.index == key[3])
            ev = dict(c["event"])
            ev_x = []
            exact = False
            per = {}
            for sc in ("S1", "S2"):
                o = outs[u].get(sc) or {"distinct": {}, "n": 0, "errors": 0}
                ne, de = 0, 0
                for x, cnt in o["distinct"].items():
                    if x == c["witness"]:
                        exact = True
                    e2 = dict(ev); e2["CommandLine"] = x
                    try:
                        miss = matcher.evaluate(rule.doc, e2) is False
                    except Exception:
                        miss = False
                    if miss:
                        ne += cnt; de += 1
                        if len(ev_x) < 5:
                            ev_x.append(x)
                per[sc] = {"n": o["n"], "errors": o["errors"], "distinct": len(o["distinct"]),
                           "evading_draws": ne, "evading_distinct": de,
                           "missing_mechanisms": o.get("missing_mechanisms")}
            gen_out = collections.Counter()
            for x in ev_x:
                signal.alarm(30)
                try:
                    g = prof.generates(c["original"], x)
                    gen_out["in_exact" if g else "OUTSIDE_exact"] += 1
                except _TO:
                    gen_out["timeout"] += 1
                except Exception:
                    gen_out["error"] += 1
                finally:
                    signal.alarm(0)
            real = any(per[s]["evading_draws"] for s in per)
            rec.update(outcome="REALISED" if real else "NOT_FOUND", exact_hit=exact, scenarios=per,
                       generates_check=dict(gen_out))
        recs.append(rec)
        dom = key[4]
        st = "cmdline" if has_cmdline_atom(os.path.join(a.rules, key[0])) else "no_cmdline"
        mech = "+".join(sorted(c.get("mechanisms") or [])) or "<empty>"
        agg[(dom, rec["outcome"])] += 1
        by[f"{dom}|{mech}"][rec["outcome"]] += 1
        by[f"{dom}|{st}"][rec["outcome"]] += 1
        if rec.get("exact_hit"):
            agg[(dom, "EXACT_HIT")] += 1
        for k, v in (rec.get("generates_check") or {}).items():
            agg[(dom, "generates:" + k)] += v
        if rec["outcome"] == "REALISED":
            rules_real[dom].add(key[0])
    with open(a.out, "w", encoding="utf-8") as fh:
        for r in recs:
            fh.write(json.dumps(r, ensure_ascii=True) + "\n")
    summ = {}
    for dom in ("trimmed", "all"):
        n_ev = sum(v for (d, o), v in agg.items() if d == dom and o in ("REALISED", "NOT_FOUND"))
        k = agg[(dom, "REALISED")]
        lo, hi = cp(k, n_ev) if n_ev else (None, None)
        summ[dom] = {"units": sum(v for (d, o), v in agg.items() if d == dom and o in ("REALISED", "NOT_FOUND", "NO_EVENT", "NOT_GENERATED")),
                     "with_event_and_outputs": n_ev, "REALISED": k, "NOT_FOUND": agg[(dom, "NOT_FOUND")],
                     "NO_EVENT": agg[(dom, "NO_EVENT")], "NOT_GENERATED": agg[(dom, "NOT_GENERATED")],
                     "EXACT_HIT": agg[(dom, "EXACT_HIT")], "share_REALISED": (k / n_ev) if n_ev else None,
                     "cp95": [lo, hi], "rules_with_a_REALISED_unit": len(rules_real[dom]),
                     "generates_check": {kk.split(":", 1)[1]: v for (d, kk), v in agg.items() if d == dom and kk.startswith("generates:")}}
    summ["by"] = {k: dict(v) for k, v in sorted(by.items())}
    print(json.dumps(summ, indent=1))
    if a.json:
        json.dump(summ, open(a.json, "w"), indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("prep", "check"))
    for k in ("--capture", "--models", "--out", "--outputs", "--rules", "--json"):
        ap.add_argument(k)
    ap.add_argument("--n", type=int, default=500)
    a = ap.parse_args()
    (prep if a.mode == "prep" else check)(a)


if __name__ == "__main__":
    main()
