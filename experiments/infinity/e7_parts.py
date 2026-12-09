#!/usr/bin/env python3
"""E7 (registry), full run: exp_deploy.py's computation in parts, with a per-detector checkpoint.

A single exp_deploy.py process would need about 17 h for all 768 v3 records against the 516,039
distinct OpTC events (estimated from the smoke test: 210 s for 40 records against one day). This
script computes the same thing with exp_deploy.py's own functions:
- the same detector list (B0 per rule; H per (rule, tool) when P1 and P3 hold and a YAML exists,
  after ``backend_check.translate_doc``), the same skip reasons;
- the same event sets (AMIDES attacks, AMIDES evasions, OpTC benign via ``load_days``) and the same
  SQLite table (``make_db`` over the union of fields);
- per detector the same ``convert``, ``engine_matches``, ``_safe_eval`` and ``classify``, and the
  same counters.
Detectors are split into parts by SHA-256 of the detector key. Each finished detector is appended
to its part's file with its counters, so a restarted part skips it. ``aggregate`` sums the
counters, checks that every detector is present exactly once, and writes deploy.json in
exp_deploy.py's layout.

  run:        e7_parts.py run --part K/M <common>
  aggregate:  e7_parts.py aggregate --parts M <common>
"""
import argparse
import hashlib
import json
import os
import sys
import time
from collections import Counter

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import backend_check as bc
import exp_deploy as xd


def common(ap):
    ap.add_argument("--records", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--attacks", required=True)
    ap.add_argument("--evasions", required=True)
    ap.add_argument("--days", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=0, help="first N records only (validation)")


def detectors(a):
    """exp_deploy.main's detector construction, unchanged."""
    paths = xd.rule_paths(a.rules)
    with open(a.records, encoding="utf-8") as fh:
        recs = [json.loads(line) for line in fh]
    if a.limit:
        recs = recs[:a.limit]
    dets, skipped = {}, Counter()
    for r in recs:
        if r["rule"] not in paths:
            skipped["rule file not found"] += 1
            continue
        doc = xd.original_doc(paths[r["rule"]], r["title"])
        if doc is None:
            skipped["rule does not compile"] += 1
            continue
        rk = r["rule"] + "|" + r["title"]
        dets.setdefault(("B0", rk), doc)
        h = r.get("hardening") or {}
        if h.get("p1") is True and h.get("p3") is True and h.get("yaml"):
            nd, _, _ = bc.translate_doc(yaml.safe_load(h["yaml"]))
            if nd is None:
                skipped["H: portable translation not validated"] += 1
            else:
                dets[("H", rk, r["tool"])] = nd
    return dets, skipped


def event_sets(a):
    with open(a.attacks, encoding="utf-8") as fh:
        attacks = [r["event"] for r in json.load(fh)]
    benign, days = xd.load_days(a.days)
    benign = [{k: e[k] for k in ("Image", "ParentImage", "CommandLine", "User") if e.get(k)}
              for e in benign]
    sets = {"attack": attacks, "benign": benign}
    with open(a.evasions, encoding="utf-8") as fh:
        sets["evasion"] = [r["event"] for r in json.load(fh)]
    return sets, days


def part_of(dk, m):
    return int(hashlib.sha256(("E7/part/v1/" + json.dumps(list(dk))).encode()).hexdigest(), 16) % m


def run(a):
    K, M = map(int, a.part.split("/"))
    t0 = time.time()
    dets, _ = detectors(a)
    sets, _ = event_sets(a)
    fields = set()
    for d in dets.values():
        fields |= xd.detection_fields(d)
    for evs in sets.values():
        for e in evs:
            fields |= set(e)
    dbs = {k: xd.make_db(v, fields) for k, v in sets.items()}
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, f"e7_part{K}of{M}.jsonl")
    done = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            done = {tuple(json.loads(line)["det"]) for line in fh}
    mine = [dk for dk in dets if part_of(dk, M) == K]
    print(f"part {K}/{M}: {len(mine)} detectors, {len(done)} already done, "
          f"setup {time.time() - t0:.0f}s", flush=True)
    with open(path, "a", encoding="utf-8") as out:
        for n, dk in enumerate(mine):
            if dk in done:
                continue
            doc, kind, C = dets[dk], dk[0], Counter()
            row = {"det": list(dk)}
            try:
                qs = xd.convert(doc)
                C[(kind, "converted")] += 1
            except Exception as e:  # noqa: BLE001  (as exp_deploy: every conversion error is recorded)
                C[(kind, "conversion_error", type(e).__name__)] += 1
                row["conversion_error"] = bc._msg(e)
                qs = None
            if qs is not None:
                text = yaml.safe_dump(doc, allow_unicode=True)
                for sname, evs in sets.items():
                    try:
                        eng = xd.engine_matches(dbs[sname], qs)
                    except Exception as e:  # noqa: BLE001  (as exp_deploy: every query error is recorded)
                        C[(kind, sname, "query_error", type(e).__name__)] += 1
                        row[sname] = {"query_error": bc._msg(e)}
                        continue
                    ref, und = set(), 0
                    for j, ev in enumerate(evs):
                        v = xd._safe_eval(doc, ev)
                        if v is None:
                            und += 1
                        elif v:
                            ref.add(j)
                    only_eng, only_ref = sorted(eng - ref), sorted(ref - eng)
                    C[(kind, sname, "events_compared")] += len(evs)
                    C[(kind, sname, "matcher_matches")] += len(ref)
                    C[(kind, sname, "engine_matches")] += len(eng)
                    C[(kind, sname, "undecided_by_matcher")] += und
                    C[(kind, sname, "detectors_agreeing_on_all_events")] += int(not only_eng and not only_ref)
                    for j in only_eng:
                        C[(kind, sname, "engine_only", xd.classify(evs[j], text))] += 1
                    for j in only_ref:
                        C[(kind, sname, "matcher_only", xd.classify(evs[j], text))] += 1
                    row[sname] = {"engine_only": only_eng[:50], "matcher_only": only_ref[:50],
                                  "n_engine_only": len(only_eng), "n_matcher_only": len(only_ref)}
            row["counts"] = [[list(k), v] for k, v in C.items()]
            out.write(json.dumps(row) + "\n")
            out.flush()
            print(f"{n + 1}/{len(mine)} {kind} {time.time() - t0:.0f}s", flush=True)


def aggregate(a):
    dets, skipped = detectors(a)
    with open(a.attacks, encoding="utf-8") as fh:
        n_att = len(json.load(fh))
    with open(a.evasions, encoding="utf-8") as fh:
        n_eva = len(json.load(fh))
    rows = {}
    for K in range(a.parts):
        p = os.path.join(a.out, f"e7_part{K}of{a.parts}.jsonl")
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                if tuple(r["det"]) in rows:
                    raise SystemExit(f"duplicate detector {r['det']}")
                rows[tuple(r["det"])] = r
    missing = [dk for dk in dets if dk not in rows]
    if missing:
        raise SystemExit(f"{len(missing)} detectors not evaluated yet")
    if set(rows) - set(dets):
        raise SystemExit("records hold detectors outside the plan")
    C = Counter()
    for r in rows.values():
        for k, v in r["counts"]:
            C[tuple(k)] += v
    benign, days = xd.load_days(a.days)
    J = {" | ".join(map(str, k)): v for k, v in sorted(C.items(), key=lambda kv: str(kv[0]))}
    summary = {"code_version": xd.code_version(), "experiment": "E7 (e7_parts.py)",
               "engine": "pySigma sqlite backend, SQLite with REGEXP = Python re",
               "detectors": Counter(k[0] for k in dets), "skipped": dict(skipped),
               "events": {"attack": n_att, "benign": len(benign), "evasion": n_eva},
               "days": days, "counts": J}
    with open(os.path.join(a.out, "deploy.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=1, default=str)
    print(json.dumps(summary, indent=1, default=str))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    common(p)
    p.add_argument("--part", required=True)
    g = sub.add_parser("aggregate")
    common(g)
    g.add_argument("--parts", type=int, required=True)
    a = ap.parse_args()
    (run if a.cmd == "run" else aggregate)(a)


if __name__ == "__main__":
    main()
