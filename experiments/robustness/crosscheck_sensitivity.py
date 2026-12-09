"""Sensitivity of the cross-check, measured with planted soundness errors from real data.

Research extension; supersedes nothing in the submitted manuscript.

A ROBUST verdict computed with fewer modifiers (``--modifiers regular``) is a wrong verdict for
the full generator whenever the full analysis (``--modifiers all``) finds the pair EVADABLE: in
effect a planted soundness error, on real rules and profiles. Running ``exp_crosscheck.py`` on the
``regular`` records with the full generator (``--modifiers all``) shows how many of these errors
the cross-check's sampling catches. ROBUST verdicts that stay ROBUST under the full generator must
draw no contradiction (a false alarm would be a soundness problem of one of the two analyses).

Usage:
    python crosscheck_sensitivity.py --full OUT/universal/universal_records.jsonl \
        --weak OUT/universal_regular/universal_records.jsonl \
        --crosscheck OUT/xc_sensitivity/crosscheck_records.jsonl --out data/crosscheck_sensitivity.json
"""
from __future__ import annotations

import argparse
import json
from collections import Counter


def verdicts(path):
    out = {}
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        for pr in r.get("profiles", []):
            for dom in ("all", "trimmed"):
                if dom in pr:
                    out[(r["rule"], r["title"], r["tool"], pr["profile"], dom)] = pr[dom]["verdict"]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", required=True)
    ap.add_argument("--weak", required=True)
    ap.add_argument("--crosscheck", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    full, weak = verdicts(a.full), verdicts(a.weak)
    checked = {}
    for line in open(a.crosscheck, encoding="utf-8"):
        r = json.loads(line)
        for d in r.get("checks", []):
            if d["kind"] != "robust":
                continue
            k = (r["rule"], r["title"], r["tool"], d["profile"], d["domain"])
            checked[k] = ("error" if "error" in d else
                          "caught" if d["contradictions"] else "clean")
    c = Counter()
    for k, v in weak.items():
        if v != "ROBUST":
            continue
        truth = full.get(k, "MISSING")
        c[(truth, checked.get(k, "not checked"))] += 1
    planted = sum(n for (t, _), n in c.items() if t == "EVADABLE")
    caught = c[("EVADABLE", "caught")]
    s = {"weak_robust_verdicts": sum(c.values()),
         "planted_errors (weak ROBUST, full EVADABLE)": planted,
         "caught": caught,
         "missed": c[("EVADABLE", "clean")],
         "unchecked_or_error": planted - caught - c[("EVADABLE", "clean")],
         "catch_rate_of_checked": round(caught / (caught + c[("EVADABLE", "clean")]), 4)
         if caught + c[("EVADABLE", "clean")] else None,
         "consistent (weak and full ROBUST)": sum(n for (t, _), n in c.items() if t == "ROBUST"),
         "false_alarms (full ROBUST, contradiction)": c[("ROBUST", "caught")],
         "table": {f"{t} / {x}": n for (t, x), n in sorted(c.items())}}
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(s, fh, indent=2)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
