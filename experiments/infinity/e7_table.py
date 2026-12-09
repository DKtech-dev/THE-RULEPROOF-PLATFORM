#!/usr/bin/env python3
"""Tabulate E7 (amendment A2) from deploy.json: aggregates only (R39).

Written by C on 2026-12-08, before the full run's deploy.json was seen. It reads only the
summed counters that ``e7_parts.py aggregate`` writes, and prints, per detector family (B0, H)
and event set (attack, benign, evasion):

- detectors, converted, conversion errors by exception type, query errors by exception type;
- detectors that agree with RuleProof's matcher on every event of the set;
- events compared, engine matches, matcher matches, events the matcher left undecided;
- disagreements by direction (engine only / matcher only) and by cause (exp_deploy.classify:
  non-ascii-case, regex, other).

It also checks the counters' internal consistency:
  events_compared == (converted - query errors on the set) * events in the set,
and reports every failed check. It never drops or rescales a counter.

Usage: e7_table.py deploy.json [--json out.json]
"""
import json
import sys
from collections import defaultdict

SETS = ("attack", "benign", "evasion")


def main(argv):
    path = argv[0]
    out_json = argv[argv.index("--json") + 1] if "--json" in argv else None
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    C = {tuple(k.split(" | ")): v for k, v in d["counts"].items()}
    n_events = {"attack": d["events"]["attack"], "benign": d["events"]["benign"],
                "evasion": d["events"]["evasion"]}
    fams = sorted(d["detectors"])
    res, problems = {}, []
    for f in fams:
        conv = C.get((f, "converted"), 0)
        conv_err = {k[2]: v for k, v in C.items() if k[0] == f and k[1] == "conversion_error"}
        fr = {"detectors": d["detectors"][f], "converted": conv, "conversion_errors": conv_err}
        if conv + sum(conv_err.values()) != d["detectors"][f]:
            problems.append(f"{f}: converted + conversion errors != detectors")
        for s in SETS:
            g = lambda *k: C.get((f, s) + k, 0)  # noqa: E731
            qerr = {k[3]: v for k, v in C.items() if k[:3] == (f, s, "query_error")}
            dis = defaultdict(dict)
            for k, v in C.items():
                if k[:2] == (f, s) and k[2] in ("engine_only", "matcher_only"):
                    dis[k[2]][k[3]] = v
            row = {"query_errors": qerr,
                   "evaluated": conv - sum(qerr.values()),
                   "agreeing_on_all_events": g("detectors_agreeing_on_all_events"),
                   "events_in_set": n_events[s],
                   "events_compared": g("events_compared"),
                   "engine_matches": g("engine_matches"),
                   "matcher_matches": g("matcher_matches"),
                   "undecided_by_matcher": g("undecided_by_matcher"),
                   "engine_only": dict(dis["engine_only"]),
                   "matcher_only": dict(dis["matcher_only"])}
            if row["events_compared"] != row["evaluated"] * n_events[s]:
                problems.append(f"{f}/{s}: events_compared {row['events_compared']} != "
                                f"{row['evaluated']} x {n_events[s]}")
            eo, mo = sum(row["engine_only"].values()), sum(row["matcher_only"].values())
            if row["engine_matches"] - row["matcher_matches"] != eo - mo:
                problems.append(f"{f}/{s}: match difference != engine_only - matcher_only")
            fr[s] = row
        res[f] = fr
    print(f"code {d.get('code_version')}; events {n_events}; days {len(d.get('days', []))}; "
          f"skipped {d.get('skipped')}")
    print("| Family | Set | Detectors evaluated | Agree on every event | Engine matches | "
          "Matcher matches | Matcher undecided | Engine only (by cause) | Matcher only (by cause) |")
    print("|---|---|---|---|---|---|---|---|---|")
    for f in fams:
        for s in SETS:
            r = res[f][s]
            fmt = lambda m: (str(sum(m.values())) + (" (" + ", ".join(f"{k} {v}" for k, v in sorted(m.items())) + ")" if m else ""))  # noqa: E731
            print(f"| {f} | {s} | {r['evaluated']} of {res[f]['detectors']} | "
                  f"{r['agreeing_on_all_events']} | {r['engine_matches']} | {r['matcher_matches']} | "
                  f"{r['undecided_by_matcher']} | {fmt(r['engine_only'])} | {fmt(r['matcher_only'])} |")
    for f in fams:
        print(f"{f}: converted {res[f]['converted']} of {res[f]['detectors']}; conversion errors "
              f"{res[f]['conversion_errors']}; query errors "
              + "; ".join(f"{s} {res[f][s]['query_errors']}" for s in SETS))
    print("consistency:", "OK" if not problems else "PROBLEMS")
    for p in problems:
        print("  -", p)
    if out_json:
        with open(out_json, "w", encoding="utf-8") as fh:
            json.dump({"source": path, "families": res, "problems": problems}, fh, indent=1)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
