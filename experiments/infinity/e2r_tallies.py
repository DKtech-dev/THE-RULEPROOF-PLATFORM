"""E2-R aggregate tallies (account C; R-C-4 with amendments A1, A2, and the registry's
"Censoring and estimands for E2-R and E2-ext", 2026-12-07 01:39 UTC). Written before any E2-R
outcome was tabulated. Aggregates only: no keys, rule names or witnesses are printed.

Sample. u* is the smallest population rank started on neither host (a unit is started when it
has a record). The primary sample is every unit with rank < u*. Units at or above u* are a
separate row.

Estimand. Primary share = attempted units whose every group is VERIFIED least within the
budget (900 s, 5 GiB) / attempted units, with 95% Clopper-Pearson. Time-outs, MemoryError,
worker deaths, CHECKER_ERROR and INFEASIBLE / SOLVER_UNKNOWN groups count as not certified.
Bound: reachable share = (certified + resource-limited) / attempted, where resource-limited
means a time-out, MemoryError, worker death or resource CHECKER_ERROR (exit -6 or -9), with no
group contradicting certification.

Separate rows (never pooled with the primary row):
  - paused: units whose [start_utc, end_utc] overlaps a memory-guard PAUSE..RESUME interval
    (the wall-clock budget kept running while paused);
  - running at the stop time: start < stop <= end.

Censoring profile: for certified against resource-limited units, the distributions (min,
quartiles, max) of the number of modelled modifiers, v3 trimmed decision time, number of
selections and regex bytes of the rule, and counts per tool. Descriptive only.
Clustering: distinct rules attempted, and with at least one certified unit.

  python e2r_tallies.py --population POP.jsonl --e2r C=FILE [--e2r B=FILE] --v3 V3.jsonl \
      --rules DIR [--guard-log LOG ...] [--stop 2026-12-11T06:00:00Z] --out out.json
"""
from __future__ import annotations

import argparse
import collections
import datetime
import json
import os
import re
import statistics

import yaml

from e2_tallies import cp, frac  # exact Clopper-Pearson, same as the E2 tallies

RESOURCE_CE = re.compile(r"CHECKER_ERROR exit=-(6|9)\b")


def ts(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))


def quart(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    q = statistics.quantiles(xs, n=4) if len(xs) > 1 else [xs[0]] * 3
    return {"n": len(xs), "min": xs[0], "q1": round(q[0], 2), "median": round(q[1], 2),
            "q3": round(q[2], 2), "max": xs[-1]}


def pauses(paths):
    out, start = [], None
    for path in paths:
        for line in open(path, encoding="utf-8"):
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "PAUSE":
                start = ts(parts[0])
            elif len(parts) >= 2 and parts[1] == "RESUME" and start is not None:
                out.append((start, ts(parts[0])))
                start = None
    if start is not None:
        out.append((start, datetime.datetime.max.replace(tzinfo=datetime.timezone.utc)))
    return out


def rule_size(rules_dir, rule):
    try:
        d = yaml.safe_load(open(os.path.join(rules_dir, rule), encoding="utf-8"))["detection"]
    except Exception:
        return None, None
    sel = [k for k in d if k != "condition"]
    rx = 0

    def walk(x):
        nonlocal rx
        if isinstance(x, dict):
            for k, v in x.items():
                if "|re" in k:
                    for s in (v if isinstance(v, list) else [v]):
                        rx += len(str(s).encode())
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk({k: d[k] for k in sel})
    return len(sel), rx


def classify(r):
    """'certified', 'resource-limited', 'no feasible group', or 'not certified (decided)'.

    Correction (2026-12-07 09:59 UTC, before any E2-R or E2-ext outcome was tabulated; G6
    re-check of the merged E2 file): an INFEASIBLE group (the condition group has no
    satisfying event, exp_certify.task_least) needs no repair and does not count against
    certification. The first version (52b8060) counted it as "not certified (decided)",
    which disagreed with E2's registered unit class (e2v4_actions/analyse.py unit_class:
    CERTIFIED = every group VERIFIED least or INFEASIBLE, at least one VERIFIED). This
    version follows unit_class; a unit whose every group is INFEASIBLE is its own class."""
    err = r.get("error")
    groups = r.get("groups") if not err else (r.get("partial_groups") or [])
    outs = [(g.get("outcome") or "") for g in groups or []]
    bad = [o for o in outs if o and not o.startswith("VERIFIED least") and o != "INFEASIBLE"]
    resource_bad = [o for o in bad if RESOURCE_CE.match(o)]
    if not err and outs and not bad and "" not in outs:
        if not any(o.startswith("VERIFIED least") for o in outs):
            return "no feasible group"
        return "certified"
    if bad and len(resource_bad) < len(bad):
        return "not certified (decided)"        # INFEASIBLE, SOLVER_UNKNOWN, REJECTED, other
    if err and not (err == "timeout" or err == "MemoryError" or err.startswith("worker died")):
        return "not certified (decided)"        # a software error, not a resource limit
    return "resource-limited"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--population", required=True)
    ap.add_argument("--e2r", action="append", required=True)
    ap.add_argument("--v3", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--guard-log", action="append", default=[])
    ap.add_argument("--stop", default="2026-12-11T06:00:00Z")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    stop = ts(a.stop)
    pop = [json.loads(line) for line in open(a.population, encoding="utf-8")]
    rank = {tuple(p["key"]): p["rank_index"] for p in pop}
    stratum = {tuple(p["key"]): p["stratum"] for p in pop}
    v3 = {}
    for line in open(a.v3, encoding="utf-8"):
        r = json.loads(line)
        for pr in r.get("profiles", []):
            v3[(r["rule"], r["title"], r["tool"], pr["profile"])] = (
                len(pr.get("modelled", [])), (pr.get("trimmed") or {}).get("seconds"))
    P = pauses(a.guard_log)
    recs = {}
    for spec in a.e2r:
        label, path = spec.split("=", 1)
        for line in open(path, encoding="utf-8"):
            r = json.loads(line)
            k = tuple(r["key"])
            if k in recs:
                raise SystemExit("a unit has records on two hosts or twice")
            recs[k] = (label, r)
    started = {rank[k] for k in recs}
    ustar = next(i for i in range(len(pop) + 1) if i not in started)
    rows = collections.defaultdict(lambda: collections.Counter())
    prof = collections.defaultdict(lambda: collections.defaultdict(list))
    rules_att, rules_cert = set(), set()
    sizes = []
    for k, (label, r) in recs.items():
        e = r.get("e2r", {})
        s0, s1 = ts(e["start_utc"]), ts(e["end_utc"])
        cls = classify(r)
        if any(s0 < b and a_ < s1 for a_, b in P):
            row = "paused (separate)"
        elif s0 < stop <= s1:
            row = "running at stop time (separate)"
        elif rank[k] >= ustar:
            row = "rank >= u* (separate)"
        else:
            row = "primary"
        for lab in (row, f"{row} | host {label}", f"{row} | {stratum[k]}"):
            rows[lab][cls] += 1
        if row != "primary":
            continue
        rules_att.add(k[0])
        if cls == "certified":
            rules_cert.add(k[0])
            sizes += [g.get("least_states") for g in r["groups"]]
        if cls in ("certified", "resource-limited"):
            nmod, v3s = v3.get(k[:4], (None, None))
            nsel, rxb = rule_size(a.rules, k[0])
            for name, val in (("modelled modifiers", nmod), ("v3 decision s", v3s),
                              ("selections", nsel), ("regex bytes", rxb)):
                prof[cls][name].append(val)
            prof[cls]["tools"].append(k[2])
    out = {"u_star_rank_index": ustar, "units_with_records": len(recs), "rows": {}}
    for lab, c in sorted(rows.items()):
        n = sum(c.values())
        out["rows"][lab] = {"attempted": n, "counts": dict(c),
                            "primary_share_certified": frac(c["certified"], n),
                            "reachable_share_bound": frac(c["certified"] + c["resource-limited"], n)}
    out["least_states_certified_groups"] = quart(sizes)
    out["rules"] = {"attempted": len(rules_att), "with_certified_unit": len(rules_cert)}
    out["censoring_profile"] = {
        cls: {**{name: quart(v) for name, v in d.items() if name != "tools"},
              "tools": dict(collections.Counter(d["tools"]).most_common())}
        for cls, d in prof.items()}
    out["guard_pauses"] = len(P)
    json.dump(out, open(a.out, "w"), indent=1, default=str)
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
