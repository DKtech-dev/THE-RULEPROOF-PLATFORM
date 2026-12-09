#!/usr/bin/env python3
"""Tabulate E6 amendment A3 (measures (b)-(d)) from baseline_empirical.json: aggregates only (R39).

Written by C on 2026-12-08, before the A3 run's output was seen. It reads the driver's
``summary`` (and, for two checks only, its per-pair ``rows``, which stay private), and prints:

(b) per detector: pairs where it exists, replayed variants, detected, undecided by the
    matcher, pairs with a miss (a pair with an undecided variant counts as a pair with a miss in
    the driver; the undecided count is shown beside it), over its own pairs and over the pairs
    where H exists (same samples for every detector);
(c) per detector: rules or (rule, tool) pairs, with any false positive on the SOCBED validation
    split, on the full public sample and on its distinct command lines; B4 at both points;
(d) B4's verdicts on the public Evasion_Cmdline events.

Checks against the registration (E6 A3): 68 pairs and 260 (pair, event) units expected; H on
29 pairs. A mismatch is printed, never corrected.

Usage: e6emp_table.py baseline_empirical.json [--json out.json]
"""
import json
import sys

REG = {"pairs": 68, "events": 260, "h_pairs": 29}


def main(argv):
    path = argv[0]
    out_json = argv[argv.index("--json") + 1] if "--json" in argv else None
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    s, rows = d["summary"], d.get("rows", [])
    t = s["totals"]
    notes = []
    if t.get("pairs") != REG["pairs"]:
        notes.append(f"pairs {t.get('pairs')} != registered {REG['pairs']}")
    if t.get("events") != REG["events"]:
        notes.append(f"(pair, event) units {t.get('events')} != registered {REG['events']}")
    if s["detection"].get("H", {}).get("pairs") != REG["h_pairs"]:
        notes.append(f"H pairs {s['detection'].get('H', {}).get('pairs')} != registered {REG['h_pairs']}")
    # H's registered prediction: every replayed variant detected on its pairs
    h_rows = [r for r in rows if "H" in r.get("present", [])]
    h_miss_pairs = sum(r["detected"].get("H", 0) < r["replayed"] for r in h_rows)
    h_und = sum(r["undecided"].get("H", 0) for r in h_rows)
    print(f"code {s.get('code_version')}; samples {s.get('samples')} seed {s.get('seed')}; totals {t}")
    print("(b) detection of replayed variants")
    print("| Detector | Pairs | Replayed | Detected | Undecided | Share detected | Pairs with a miss | "
          "On the H pairs: replayed | detected | share |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for k, v in s["detection"].items():
        h = s["detection_on_pairs_with_H"].get(k, {})
        sh = f"{v['detected'] / v['replayed']:.4f}" if v["replayed"] else "n/a"
        hh = f"{h['detected'] / h['replayed']:.4f}" if h.get("replayed") else "n/a"
        print(f"| {k} | {v['pairs']} | {v['replayed']} | {v['detected']} | {v['undecided']} | {sh} | "
              f"{v['pairs_with_a_miss']} | {h.get('replayed')} | {h.get('detected')} | {hh} |")
    print(f"H: pairs with a miss {h_miss_pairs} of {len(h_rows)}; undecided H evaluations {h_und}")
    print("(c) false positives (SOCBED)")
    print(json.dumps(s["false_positives"], indent=1))
    print("benign events:", s.get("benign_events"))
    print("(d) AMIDES Evasion_Cmdline:", s.get("amides_evasions_cmdline"))
    print("registration checks:", "OK" if not notes else "MISMATCH")
    for n in notes:
        print("  -", n)
    if out_json:
        with open(out_json, "w", encoding="utf-8") as fh:
            json.dump({"source": path, "summary": s, "h_pairs_with_a_miss": h_miss_pairs,
                       "h_undecided": h_und, "registration_checks": notes}, fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
