"""E6 amendment A1: false positives on DARPA OpTC benign telemetry. See EXPERIMENT_REGISTRY.md,
"E6 amendment A1", and BENIGN_DATASETS.md.

Input: one or more day directories written by scripts/optc_benign_extract.py (events.jsonl,
meta.json). A day is used only if its MD5 matched the published one. Each event is one
distinct (Image, ParentImage, CommandLine, User) with its number of occurrences ("count") and
of clients ("hosts").

Detectors, per v3 record: B0 original, B1 windash everywhere, B2 generic normalisation, B3
model-informed normalisation (exp_baselines.Builder), H OMEGA's hardened rule where P1 and P3
hold. B4 (AMIDES misuse SVC) at both E6 operating points, on the AMIDES-normalised command line.
B0-B2 depend on the rule only and are evaluated once per rule; B3 and H once per pair.

Output (aggregate counts only; no event content, no rule names):
<out>/optc_fp.json. Per detector:
- pairs (or rules) with at least one false positive;
- distinct matched events and matched occurrences, with the denominators;
- the same restricted to rules whose detection uses no field OpTC lacks.

    python exp_optc_fp.py --records <v3>/universal_records.jsonl --rules <sigma>/rules/windows/process_creation \
        --models <argfuscator>/models --days <optc>/2019-09-16 [...] \
        [--amides-model <zip> --benign <amides>/data/socbed/process_creation] --out <dir>
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from exp_baselines import (Amides, Builder, _safe_eval, code_version, original_doc,  # noqa: E402
                           rule_paths, split_lines)

OPTC_FIELDS = {"Image", "ParentImage", "CommandLine", "User"}


def detection_fields(doc) -> set:
    """Field names used in the rule's detection (keyword lists contribute none)."""
    out = set()

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                out.add(str(k).split("|")[0])
        elif isinstance(x, list):
            for y in x:
                walk(y)

    for name, sel in (doc.get("detection") or {}).items():
        if name in ("condition", "timeframe"):
            continue
        walk(sel)
    return out


def load_days(dirs):
    events, days = [], []
    for d in dirs:
        meta = json.load(open(os.path.join(d, "meta.json"), encoding="utf-8"))
        info = {"day": meta.get("day"), "md5_ok": meta.get("md5_ok"),
                "distinct_events": meta.get("distinct_events"),
                "process_create": meta.get("process_create"),
                "without_command_line": meta.get("process_create_without_command_line"),
                "clients": meta.get("members"), "reconnects": meta.get("reconnects")}
        days.append(info)
        if meta.get("md5_ok") is not True:
            continue          # reported, never used
        for line in open(os.path.join(d, "events.jsonl"), encoding="utf-8"):
            e = json.loads(line)
            events.append(e)
    # merge identical events across days
    merged = {}
    for e in events:
        k = (e["Image"], e["ParentImage"], e["CommandLine"], e["User"])
        m = merged.get(k)
        if m is None:
            merged[k] = dict(e)
        else:
            m["count"] += e["count"]
            m["hosts"] = max(m["hosts"], e["hosts"])   # per-day host sets are not kept
    return list(merged.values()), days


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--days", nargs="+", required=True)
    ap.add_argument("--amides-model")
    ap.add_argument("--benign", help="SOCBED process_creation dir (for the B4 thresholds)")
    ap.add_argument("--limit", type=int, default=0, help="first N records only (smoke tests)")
    ap.add_argument("--least", help="dir of saved least repairs (exp_certify --save-least): detector R (rho)")
    ap.add_argument("--least-records", help="least_records.jsonl of the same E2 run: R is reported only "
                    "for units whose every feasible group has a VERIFIED least repair")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    t0 = time.time()
    events, days = load_days(a.days)
    evs = [{k: e[k] for k in ("Image", "ParentImage", "CommandLine", "User") if e.get(k)}
           for e in events]
    counts = [e["count"] for e in events]
    hosts = [e["hosts"] for e in events]
    n_occ = sum(counts)
    paths = rule_paths(a.rules)
    bld = Builder(a.models)
    recs = [json.loads(l) for l in open(a.records, encoding="utf-8")]
    if a.limit:
        recs = recs[:a.limit]
    res = {}           # detector key -> {"matched": [indices], "full_coverage": bool}
    skipped = Counter()
    # Checkpoint (added 2026-12-07 after a crash at the end of a 16 h run lost every result):
    # each detector's result is appended as it is computed and reloaded on restart, but only if
    # the events are the same (fingerprint of the merged event keys, in order).
    import hashlib
    fp = hashlib.sha256(json.dumps([[e.get(k) for k in ("Image", "ParentImage", "CommandLine", "User")]
                                    for e in events]).encode()).hexdigest()
    os.makedirs(a.out, exist_ok=True)
    ckpt = os.path.join(a.out, "detectors_checkpoint.jsonl")
    if os.path.exists(ckpt):
        with open(ckpt, encoding="utf-8") as fh:
            head = json.loads(fh.readline())
            if head.get("events_sha256") == fp:
                for line in fh:
                    d = json.loads(line)
                    res[tuple(d["fk"])] = {k: d[k] for k in ("matched", "undecided", "full_coverage")}
            else:
                raise SystemExit(f"checkpoint {ckpt} is for other events; move it away first")
        print(f"resumed {len(res)} detectors from the checkpoint", flush=True)
    else:
        with open(ckpt, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"events_sha256": fp, "code_version": code_version()}) + "\n")
    ck = open(ckpt, "a", encoding="utf-8")
    for i, r in enumerate(recs):
        if r["rule"] not in paths:
            skipped["rule file not found"] += 1
            continue
        doc = original_doc(paths[r["rule"]], r["title"])
        if doc is None:
            skipped["rule does not compile"] += 1
            continue
        cover = detection_fields(doc) <= OPTC_FIELDS
        dets = {k: d for k, (d, _) in bld.docs(doc, r["tool"]).items() if d is not None}
        h = r.get("hardening") or {}
        if h.get("p1") is True and h.get("p3") is True and h.get("yaml"):
            dets["H"] = yaml.safe_load(h["yaml"])
        rk = r["rule"] + "|" + r["title"]
        for k, d in dets.items():
            fk = (k, rk) if k in ("B0", "B1", "B2") else (k, rk, r["tool"])
            if fk in res:
                continue
            m, und = [], 0
            for j, ev in enumerate(evs):
                v = _safe_eval(d, ev)
                if v is None:
                    und += 1
                elif v:
                    m.append(j)
            res[fk] = {"matched": m, "undecided": und, "full_coverage": cover}
            ck.write(json.dumps({"fk": list(fk), **res[fk]}) + "\n")
            ck.flush()
        print(f"{i + 1}/{len(recs)} records, {len(res)} detectors, {time.time() - t0:.0f}s", flush=True)

    # detector R: the least repair rho, per complete (rule, title, tool, profile) unit
    rho_info = None
    if a.least:
        import least_match as lm
        saved = lm.load_dir(a.least)
        complete = set()
        incomplete = 0
        if a.least_records:
            for line in open(a.least_records, encoding="utf-8"):
                r = json.loads(line)
                gs = r.get("groups") or []
                ok = ("error" not in r and gs and all(g.get("outcome") in ("VERIFIED least", "INFEASIBLE")
                                                       for g in gs))
                k = (r["key"][0], r["key"][1], r["key"][2], r["key"][3])
                if ok:
                    complete.add(k)
                else:
                    incomplete += 1
        recs_by_rule = {(r["rule"], r["title"]) for r in recs}
        units = 0
        for k, reps in saved.items():
            if (k[0], k[1]) not in recs_by_rule or (a.least_records and k not in complete):
                continue
            b0 = res.get(("B0", k[0] + "|" + k[1]))
            if b0 is None:
                continue
            b0set = set(b0["matched"])
            m, und = [], 0
            for j, ev in enumerate(evs):
                v = lm.rho_flags(reps, ev, j in b0set)
                if v is None:
                    und += 1
                elif v:
                    m.append(j)
            res[("R", k[0] + "|" + k[1], k[2], k[3])] = {"matched": m, "undecided": und,
                                                          "full_coverage": b0["full_coverage"]}
            units += 1
        rho_info = {"units_evaluated": units, "units_with_saved_repairs": len(saved),
                    "units_incomplete_in_E2": incomplete if a.least_records else None,
                    "note": "R units are (rule, tool, profile); only units whose every feasible "
                            "group has a VERIFIED least repair"}

    def agg(keys):
        out = {}
        for k in ("B0", "B1", "B2", "B3", "H", "R"):
            vals = [v for fk, v in res.items() if fk[0] == k and fk in keys]
            ev_any = set().union(*[set(v["matched"]) for v in vals]) if vals else set()
            out[k] = {"units": len(vals),
                      "units_with_any_fp": sum(bool(v["matched"]) for v in vals),
                      "fp_distinct_total": sum(len(v["matched"]) for v in vals),
                      "fp_occurrences_total": sum(counts[j] for v in vals for j in v["matched"]),
                      "distinct_events_matched_by_any_unit": len(ev_any),
                      "max_hosts_of_a_matched_event": max((hosts[j] for j in ev_any), default=0),
                      "undecided_total": sum(v["undecided"] for v in vals)}
        return out

    allk = set(res)
    covk = {fk for fk, v in res.items() if v["full_coverage"]}
    summary = {"code_version": code_version(),
               "source": "Corrected DARPA OpTC, doi:10.57745/UXCWOC (CC-BY 4.0)",
               "days": days, "distinct_events": len(evs), "occurrences": n_occ,
               "records": len(recs), "skipped": dict(skipped),
               "units_note": "B0-B2 units are rules; B3 and H units are (rule, tool) pairs",
               "false_positives": agg(allk),
               "false_positives_rules_using_only_optc_fields": agg(covk),
               "units_needing_fields_optc_lacks": len(allk - covk),
               "units_total": len(allk),
               "rho": rho_info,
               "elapsed_s": round(time.time() - t0, 1)}
    ck.close()
    os.makedirs(a.out, exist_ok=True)
    json.dump(summary, open(os.path.join(a.out, "optc_fp.json"), "w"), indent=1)   # before B4
    if a.amides_model and a.benign:
        try:
            am = Amides(a.amides_model)
            val_norm = split_lines(os.path.join(a.benign, "validation"))
            bv = am.scores_normalized(val_norm)
            thr = {"B4@0.5": 0.5, "B4@zeroFP": max(bv) + 1e-9}
            sc = am.scores([e["CommandLine"] for e in events])
            summary["b4"] = {k: {"threshold": t, "fp_distinct": sum(x >= t for x in sc),
                                 "fp_occurrences": sum(c for x, c in zip(sc, counts) if x >= t)}
                             for k, t in thr.items()}
        except Exception as e:                      # noqa: BLE001  reported, not dropped
            summary["b4"] = {"error": f"{type(e).__name__}: {e}"[:300]}
    json.dump(summary, open(os.path.join(a.out, "optc_fp.json"), "w"), indent=1)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
