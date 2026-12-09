#!/usr/bin/env python3
# Run with:  python3 -I analyze.py <results.csv> [--out analysis.json]
"""
analyze.py - RuleProof INFINITY Windows validation analysis.

Reads a results.csv produced by run_validation.ps1 and reports, per (tool, modifier)
[i.e. per (tool, scenario)], the behavioural-equivalence rate of obfuscated variants
with EXACT Clopper-Pearson 95% confidence intervals, plus a breakdown of the
non-equivalent cases by category.

No third-party dependencies (no scipy/numpy): the Clopper-Pearson bounds use a
pure-Python regularised incomplete beta function inverted by bisection.

results.csv expected columns (extra columns are ignored):
  tool, scenario, variant_index, equivalent, category
    - scenario   : 'all' or a single modifier name (the (tool, modifier) cell)
    - equivalent : one of true/false/1/0/yes/no (case-insensitive)
    - category   : reason tag when not equivalent (e.g. exit_differs, output_differs,
                   variant_launch_failed, case_expansion, tokenisation, both_differ);
                   'equivalent' (or empty) when equivalent.
"""
import csv, math, json, argparse
from collections import defaultdict

# ---- regularised incomplete beta I_x(a,b) (Numerical Recipes style) -------
def _betacf(a, b, x):
    MAXIT, EPS, FPMIN = 300, 3.0e-12, 1.0e-30
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < FPMIN: d = FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN: d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN: c = FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN: d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN: c = FPMIN
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < EPS:
            break
    return h

def betai(a, b, x):
    """Regularised incomplete beta function I_x(a,b)."""
    if x <= 0.0: return 0.0
    if x >= 1.0: return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    bt = math.exp(lbeta + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    else:
        return 1.0 - bt * _betacf(b, a, 1.0 - x) / b

def beta_ppf(q, a, b):
    """Inverse of I_x(a,b)=q via bisection on x in [0,1]."""
    if q <= 0.0: return 0.0
    if q >= 1.0: return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if betai(a, b, mid) < q:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)

def clopper_pearson(k, n, alpha=0.05):
    """Exact Clopper-Pearson (1-alpha) interval for k successes in n trials."""
    if n == 0:
        return (float('nan'), float('nan'))
    lo = 0.0 if k == 0 else beta_ppf(alpha / 2.0, k, n - k + 1)
    hi = 1.0 if k == n else beta_ppf(1.0 - alpha / 2.0, k + 1, n - k)
    return (lo, hi)

# ---- load + analyse -------------------------------------------------------
def truthy(s):
    return str(s).strip().lower() in ('1', 'true', 'yes', 'y', 't', 'equivalent')

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('results')
    ap.add_argument('--out', default=None)
    ap.add_argument('--alpha', type=float, default=0.05)
    args = ap.parse_args()

    cells = defaultdict(lambda: {'n': 0, 'k': 0, 'cats': defaultdict(int)})
    per_mod = defaultdict(lambda: {'n': 0, 'k': 0, 'cats': defaultdict(int)})
    synthetic = False
    with open(args.results, newline='', encoding='utf-8-sig') as f:
        rd = csv.DictReader(f)
        for row in rd:
            if str(row.get('synthetic', '')).strip().lower() in ('1', 'true', 'yes'):
                synthetic = True
            tool = row['tool'].strip()
            scen = row['scenario'].strip()
            eq = truthy(row.get('equivalent', ''))
            cat = (row.get('category') or '').strip() or ('equivalent' if eq else 'unspecified')
            for bucket in (cells[(tool, scen)], per_mod[scen]):
                bucket['n'] += 1
                if eq: bucket['k'] += 1
                else: bucket['cats'][cat] += 1

    def summarise(bucket):
        n, k = bucket['n'], bucket['k']
        lo, hi = clopper_pearson(k, n, args.alpha)
        return {
            'n': n, 'equivalent': k, 'non_equivalent': n - k,
            'equivalence_rate': (k / n) if n else float('nan'),
            'ci95_low': lo, 'ci95_high': hi,
            'non_equiv_by_category': dict(sorted(bucket['cats'].items(), key=lambda x: -x[1])),
        }

    out = {
        'source': args.results,
        'synthetic': synthetic,
        'confidence': f'{int((1-args.alpha)*100)}% Clopper-Pearson (exact)',
        'per_tool_modifier': {f'{t}::{s}': summarise(b) for (t, s), b in sorted(cells.items())},
        'per_modifier_overall': {s: summarise(b) for s, b in sorted(per_mod.items())},
    }

    # pretty table to stdout
    label = ' [SYNTHETIC DATA]' if synthetic else ''
    print(f"Equivalence analysis of {args.results}{label}")
    print(f"{'tool::scenario':<34} {'n':>4} {'equiv':>6} {'rate':>7} {'95% CI':>18}  non-equiv categories")
    print('-' * 110)
    for key, s in out['per_tool_modifier'].items():
        ci = f"[{s['ci95_low']:.3f},{s['ci95_high']:.3f}]"
        cats = ', '.join(f"{c}={n}" for c, n in s['non_equiv_by_category'].items()) or '-'
        print(f"{key:<34} {s['n']:>4} {s['equivalent']:>6} {s['equivalence_rate']:>7.3f} {ci:>18}  {cats}")
    print('-' * 110)
    print("Per-modifier (pooled across tools):")
    for s_, s in out['per_modifier_overall'].items():
        ci = f"[{s['ci95_low']:.3f},{s['ci95_high']:.3f}]"
        cats = ', '.join(f"{c}={n}" for c, n in s['non_equiv_by_category'].items()) or '-'
        print(f"  {s_:<22} n={s['n']:>4} rate={s['equivalence_rate']:.3f} CI={ci}  {cats}")

    if args.out:
        with open(args.out, 'w', encoding='utf-8') as f:
            json.dump(out, f, indent=2)
        print(f"\nwrote {args.out}")

if __name__ == '__main__':
    main()
