#!/usr/bin/env python3
"""E6-A1 ρ pass, attempt 3 (registry): detector R of exp_optc_fp.py, in parts, with a per-unit
checkpoint.

Attempt 2 (``e6a1_rho_lazy.py``) evaluated about 8 units an hour in one process, with no
checkpoint. This script computes the same thing: the same event list (``load_days``, the same
fields, verified against the E6-A1 checkpoint's fingerprint), the same B0 results (read from that
checkpoint), the same unit filter (every feasible group ``VERIFIED least`` or ``INFEASIBLE`` in
``--least-records``, rule in ``--records``, B0 present), and the same ``least_match.rho_flags``
call per event. Units are split into parts by SHA-256 of the unit key. Each finished unit is
appended to the part's file, and a restarted part skips the units already there.

  run:        e6a1_rho_shard.py run --part K/M <common> --out DIR
  aggregate:  e6a1_rho_shard.py aggregate --parts M <common> --out DIR --summary optc_fp.json

``aggregate`` applies the driver's aggregation formula to R. As a check of the formula, it also
applies it to B0–H from the checkpoint and compares the result with the driver's summary.
"""
import argparse
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import e6a1_rho_lazy as lazy
import exp_optc_fp as drv
import least_match as lm


def common(ap):
    ap.add_argument("--records", required=True)
    ap.add_argument("--days", nargs="+", required=True)
    ap.add_argument("--least", required=True)
    ap.add_argument("--least-records", required=True)
    ap.add_argument("--ckpt", required=True, help="E6-A1 detectors_checkpoint.jsonl")
    ap.add_argument("--out", required=True)


def load(a):
    events, days = drv.load_days(a.days)
    evs = [{k: e[k] for k in ("Image", "ParentImage", "CommandLine", "User") if e.get(k)}
           for e in events]
    fp = hashlib.sha256(json.dumps([[e.get(k) for k in ("Image", "ParentImage", "CommandLine", "User")]
                                    for e in events]).encode()).hexdigest()
    res = {}
    with open(a.ckpt, encoding="utf-8") as fh:
        head = json.loads(fh.readline())
        if head.get("events_sha256") != fp:
            raise SystemExit("events do not match the checkpoint")
        for line in fh:
            d = json.loads(line)
            res[tuple(d["fk"])] = {k: d[k] for k in ("matched", "undecided", "full_coverage")}
    return events, days, evs, res


def plan(a, res):
    complete, incomplete = set(), 0
    with open(a.least_records, encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            gs = r.get("groups") or []
            ok = ("error" not in r and gs and all(g.get("outcome") in ("VERIFIED least", "INFEASIBLE")
                                                   for g in gs))
            k = (r["key"][0], r["key"][1], r["key"][2], r["key"][3])
            if ok:
                complete.add(k)
            else:
                incomplete += 1
    with open(a.records, encoding="utf-8") as fh:
        recs_by_rule = {(r["rule"], r["title"]) for r in map(json.loads, fh)}
    saved = lazy.LazySaved(a.least)
    units = [k for k in saved
             if (k[0], k[1]) in recs_by_rule and k in complete
             and ("B0", k[0] + "|" + k[1]) in res]
    return saved, units, incomplete


_ORIG_ATOM = lm.rb._atom_holds_on_event
_MEMO = {}
_ABSENT = object()


def _atom_memo(a, event):
    """``robustness._atom_holds_on_event`` memoised on (atom, the value of its field). The
    function reads only ``event[a.field]`` and the atom, so the result (or the ``_Abstain`` it
    raises) is the same for every event with that value. Atoms belong to the loaded unit:
    ``clear_memo`` runs before each unit, so object ids are never reused across units."""
    key = (id(a), event.get(a.field, _ABSENT) if a.field in event else _ABSENT)
    hit = _MEMO.get(key)
    if hit is None:
        try:
            hit = (True, _ORIG_ATOM(a, event))
        except lm.rb._Abstain as e:
            hit = (False, e)
        _MEMO[key] = hit
    if hit[0]:
        return hit[1]
    raise hit[1]


def clear_memo():
    _MEMO.clear()


def part_of(k, m):
    return int(hashlib.sha256(("E6-A1/rho/v1/" + json.dumps(list(k))).encode()).hexdigest(), 16) % m


def run(a):
    K, M = map(int, a.part.split("/"))
    if a.memo:
        lm.rb._atom_holds_on_event = _atom_memo
    _, _, evs, res = load(a)
    saved, units, _ = plan(a, res)
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, f"rho_part{K}of{M}.jsonl")
    done = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            done = {tuple(json.loads(line)["unit"]) for line in fh}
    mine = [k for k in units if part_of(k, M) == K]
    if a.only:
        mine, path, done = [tuple(json.loads(a.only))], os.devnull, set()
    print(f"part {K}/{M}: {len(mine)} units, {len(done)} already done", flush=True)
    with open(path, "a", encoding="utf-8") as out:
        for n, k in enumerate(mine):
            if k in done:
                continue
            clear_memo()
            reps = saved[k]
            b0 = res[("B0", k[0] + "|" + k[1])]
            b0set = set(b0["matched"])
            m, und = [], 0
            for j, ev in enumerate(evs):
                v = lm.rho_flags(reps, ev, j in b0set)
                if v is None:
                    und += 1
                elif v:
                    m.append(j)
            rec = json.dumps({"unit": list(k), "matched": m, "undecided": und,
                              "full_coverage": b0["full_coverage"]})
            out.write(rec + "\n")
            if a.only:
                print(rec, flush=True)
            out.flush()
            del reps
            print(f"{n + 1}/{len(mine)} {k[2]} profile {k[3]}", flush=True)


def agg(res, keys, counts, hosts, kinds):
    out = {}
    for kind in kinds:
        vals = [v for fk, v in res.items() if fk[0] == kind and fk in keys]
        ev_any = set().union(*[set(v["matched"]) for v in vals]) if vals else set()
        out[kind] = {"units": len(vals),
                     "units_with_any_fp": sum(bool(v["matched"]) for v in vals),
                     "fp_distinct_total": sum(len(v["matched"]) for v in vals),
                     "fp_occurrences_total": sum(counts[j] for v in vals for j in v["matched"]),
                     "distinct_events_matched_by_any_unit": len(ev_any),
                     "max_hosts_of_a_matched_event": max((hosts[j] for j in ev_any), default=0),
                     "undecided_total": sum(v["undecided"] for v in vals)}
    return out


def aggregate(a):
    events, _, _evs, res = load(a)
    counts = [e["count"] for e in events]
    hosts = [e["hosts"] for e in events]
    saved, units, incomplete = plan(a, res)
    # check of the formula: B0-H from the checkpoint must reproduce the driver's summary
    with open(a.summary, encoding="utf-8") as fh:
        s = json.load(fh)
    kinds = ("B0", "B1", "B2", "B3", "H")
    allk = set(res)
    covk = {fk for fk, v in res.items() if v["full_coverage"]}
    for name, keys in (("false_positives", allk), ("false_positives_rules_using_only_optc_fields", covk)):
        mine = agg(res, keys, counts, hosts, kinds)
        for kind in kinds:
            if mine[kind] != s[name][kind]:
                raise SystemExit(f"formula check failed: {name} {kind}")
    got = {}
    for K in range(a.parts):
        path = os.path.join(a.out, f"rho_part{K}of{a.parts}.jsonl")
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                d = json.loads(line)
                got[tuple(d["unit"])] = d
    missing = [k for k in units if k not in got]
    if missing:
        raise SystemExit(f"{len(missing)} units not evaluated yet")
    for k in units:
        d = got[k]
        res[("R", k[0] + "|" + k[1], k[2], k[3])] = {x: d[x] for x in ("matched", "undecided", "full_coverage")}
    allk = set(res)
    covk = {fk for fk, v in res.items() if v["full_coverage"]}
    r = {"R": agg(res, allk, counts, hosts, ("R",))["R"],
         "R_rules_using_only_optc_fields": agg(res, covk, counts, hosts, ("R",))["R"],
         "rho": {"units_evaluated": len(units), "units_with_saved_repairs": len(saved),
                 "units_incomplete_in_E2": incomplete},
         "formula_check": "B0-H reproduce the E6-A1 summary"}
    # paired with the unit's original rule (B0): events added and lost
    added = lost = units_adding = 0
    for k in units:
        rm = set(got[k]["matched"])
        b0 = set(res[("B0", k[0] + "|" + k[1])]["matched"])
        added += len(rm - b0)
        lost += len(b0 - rm)
        units_adding += bool(rm - b0)
    r["paired_with_B0"] = {"units_adding_events": units_adding, "events_added": added,
                           "events_lost": lost}
    with open(os.path.join(a.out, "rho_summary.json"), "w", encoding="utf-8") as fh:
        json.dump(r, fh, indent=1)
    print(json.dumps(r, indent=1))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    common(p)
    p.add_argument("--part", required=True)
    p.add_argument("--memo", action="store_true", help="memoise atom truth per field value")
    p.add_argument("--only", help="JSON unit key: evaluate just this unit, print it, write nothing")
    g = sub.add_parser("aggregate")
    common(g)
    g.add_argument("--parts", type=int, required=True)
    g.add_argument("--summary", required=True)
    a = ap.parse_args()
    (run if a.cmd == "run" else aggregate)(a)


if __name__ == "__main__":
    main()
