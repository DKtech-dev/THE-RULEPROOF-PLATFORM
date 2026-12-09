"""E4: compare the legacy auto-accepted evidence repair with the reviewed repair workflow on real
benign Sysmon telemetry, using identical chronological train / validation / test splits.

For every Windows Sysmon rule whose exclusions suppress at least one benign training event and
whose baseline exclusion verdict is EVADABLE_FREE (a catalogued low-capability evasion):
  legacy   harden_from_evidence on the training suppressions; accepted if its gate passes
  reviewed repair.review: proven candidates, defensive benefit, validation-based decision
Both are scored on the held-out test split, which neither workflow sees.
With --transfer, every legacy repair and proven candidate is also scored on all category events
of a second host, which neither workflow sees. --cap stride-samples each EventID in time order.
Usage: exp_repair_review.py <sigma_rules_dir> <baseline.jsonl.gz> <out.json> [--workers N]
       [--cap N] [--transfer other.jsonl.gz]
"""
import argparse
import glob
import gzip
import json
import os
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from ruleproof import analyses, matcher, repair  # noqa: E402
from ruleproof.limits import WallTimeout, wall_limit  # noqa: E402
from ruleproof.sigma import load_rules  # noqa: E402

CAT_EIDS = {"process_creation": {1}, "file_change": {2}, "network_connection": {3}, "process_termination": {5},
            "driver_load": {6}, "image_load": {7}, "create_remote_thread": {8}, "raw_access_thread": {9},
            "process_access": {10}, "file_event": {11}, "registry_add": {12}, "registry_delete": {12},
            "registry_set": {13}, "registry_rename": {14}, "registry_event": {12, 13, 14},
            "create_stream_hash": {15}, "pipe_created": {17, 18}, "dns_query": {22},
            "file_delete": {23, 26}, "file_delete_detected": {26}, "process_tampering": {25}}
EVENTTYPE = {"registry_add": "CreateKey", "registry_delete": "DeleteKey"}
POOLS = {}
TRANSFER = {}
SECONDS = 300


def _load(path, cap):
    pools = {}
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            event = json.loads(line)
            try:
                pools.setdefault(int(event.get("EventID")), []).append(event)
            except (TypeError, ValueError):
                continue
    for eid, events in pools.items():
        if cap and len(events) > cap:
            step = len(events) / cap
            pools[eid] = [events[int(i * step)] for i in range(cap)]
    return pools


def _init(path, seconds, cap=0, transfer=None, transfer_cap=0):
    global POOLS, SECONDS, TRANSFER
    SECONDS = seconds
    POOLS = _load(path, cap)
    TRANSFER = _load(transfer, transfer_cap) if transfer else {}


def _events(cat, pools=None):
    pools = POOLS if pools is None else pools
    events = [e for eid in sorted(CAT_EIDS[cat]) for e in pools.get(eid, [])]
    if cat in EVENTTYPE:
        events = [e for e in events if e.get("EventType") == EVENTTYPE[cat]]
    return events


def _impact(old_doc, new_doc, events):
    return repair.benign_impact(old_doc, new_doc, events, "scalar-v1")


def one(path):
    rows = []
    for rule in load_rules(path):
        ls = rule.logsource if isinstance(rule.logsource, dict) else {}
        cat = ls.get("category")
        if not rule.ok or ls.get("product") != "windows" or ls.get("service") or cat not in CAT_EIDS:
            continue
        events = _events(cat)
        if not events:
            continue
        started = time.perf_counter()
        try:
            with wall_limit(30):
                verdict = analyses.exclusions(rule).get("verdict")
        except WallTimeout:
            verdict = "TIMEOUT"
        if verdict != "EVADABLE_FREE":
            continue
        train, validation, test = repair.split_events(events)
        suppressed_train = [e for e in train if matcher.evaluate(rule.doc, e) is False
                            and matcher.evaluate(rule.doc, e, shadow=True) is True]
        if not suppressed_train:
            continue
        row = {"path": path, "title": rule.title, "category": cat, "events": len(events), "verdict": verdict,
               "splits": [len(train), len(validation), len(test)], "train_suppressed": len(suppressed_train)}
        try:
            with wall_limit(SECONDS):
                legacy = analyses.harden_from_evidence(rule, suppressed_train)
                row["legacy"] = {"accepted": legacy.get("accepted"), "why": legacy.get("why"),
                                 "verdict_after": legacy.get("exclusion_verdict_after")}
                other = _events(cat, TRANSFER) if TRANSFER else None
                if legacy.get("accepted"):
                    after = legacy["exclusion_after"]["witnessed_levels"]
                    if other is not None:
                        row["legacy"]["transfer"] = _impact(rule.doc, legacy["hardened_rule"], other)
                    row["legacy"].update(witnessed_after=after,
                                         test=_impact(rule.doc, legacy["hardened_rule"], test),
                                         validation=_impact(rule.doc, legacy["hardened_rule"], validation))
                reviewed = repair.review(rule, events)
                row["reviewed"] = {"decision": reviewed["decision"], "reasons": reviewed.get("reasons"),
                                   "recommended": reviewed.get("recommended"), "suggested": reviewed.get("suggested"),
                                   "frontier": reviewed.get("frontier"),
                                   "baseline_exposure": reviewed["baseline"].get("catalogue_exposure"), "candidates": [
                                       {"id": c["id"], "proven": c["proofs"].get("proven"),
                                        "proofs": {k: c["proofs"].get(k) for k in ("preservation", "confinement", "effect")},
                                        "benefit": c.get("defensive_benefit"), "benign": c.get("benign"),
                                        "transfer": (_impact(rule.doc, c["document"], other)
                                                     if other is not None and c["proofs"].get("proven") else None),
                                        "pareto_optimal": c.get("pareto_optimal")} for c in reviewed["candidates"]]}
                if other is not None:
                    row["transfer_events"] = len(other)
        except WallTimeout:
            row["timeout"] = True
        row["seconds"] = time.perf_counter() - started
        rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rules"); ap.add_argument("baseline"); ap.add_argument("out")
    ap.add_argument("--workers", type=int, default=5); ap.add_argument("--rule-seconds", type=int, default=300)
    ap.add_argument("--cap", type=int, default=0); ap.add_argument("--transfer")
    ap.add_argument("--transfer-cap", type=int, default=0)
    a = ap.parse_args()
    files = sorted(f for f in glob.glob(os.path.join(a.rules, "windows", "**", "*.yml"), recursive=True))
    started = time.perf_counter()
    rows = []
    with ProcessPoolExecutor(a.workers, initializer=_init, initargs=(a.baseline, a.rule_seconds, a.cap, a.transfer, a.transfer_cap)) as ex:
        for n, result in enumerate(ex.map(one, files, chunksize=4), 1):
            rows.extend(result)
            if n % 200 == 0:
                print(f"{n}/{len(files)} files, {len(rows)} load-bearing evadable rules, "
                      f"{time.perf_counter() - started:.0f}s", flush=True)
    summary = defaultdict(int)
    for r in rows:
        summary["load_bearing_rules"] += 1
        summary["verdict_" + str(r.get("verdict"))] += 1
        summary["timeouts"] += bool(r.get("timeout"))
        legacy, reviewed = r.get("legacy"), r.get("reviewed")
        if legacy and legacy.get("accepted"):
            summary["legacy_accepted"] += 1
            summary["legacy_test_new_alerts"] += legacy["test"]["new_alerts"]
            summary["legacy_test_suppressed"] += legacy["test"]["originally_suppressed"]
            summary["legacy_still_free"] += "FREE" in legacy["witnessed_after"].values()
            if legacy.get("transfer"):
                summary["legacy_transfer_new_alerts"] += legacy["transfer"]["new_alerts"]
                summary["legacy_transfer_suppressed"] += legacy["transfer"]["originally_suppressed"]
        if legacy and legacy.get("accepted"):
            summary["legacy_test_new_alerts_on_reviewed_rules"] += legacy["test"]["new_alerts"] if reviewed else 0
        if reviewed:
            decision = reviewed["decision"]
            summary["reviewed_" + decision] += 1
            key = reviewed.get("recommended") or reviewed.get("suggested")
            chosen = next((c for c in reviewed["candidates"] if c["id"] == key), None)
            if chosen:
                prefix = "recommended" if decision == "RECOMMEND" else "suggested"
                summary[prefix + "_test_new_alerts"] += chosen["benign"]["held_out_test"]["new_alerts"]
                summary[prefix + "_test_suppressed"] += chosen["benign"]["held_out_test"]["originally_suppressed"]
                summary[prefix + "_validation_new_alerts"] += chosen["benign"]["validation"]["new_alerts"]
                exposure = (chosen["benefit"] or {}).get("catalogue_exposure") or {}
                summary[prefix + "_free_exposure_before"] += exposure.get("FREE", {}).get("before", 0)
                summary[prefix + "_free_exposure_after"] += exposure.get("FREE", {}).get("after", 0)
                summary[prefix + "_level_gain"] += chosen["benefit"]["level_gain"]
                summary[prefix + "_by_candidate_" + chosen["id"]] += 1
                if chosen.get("transfer"):
                    summary[prefix + "_transfer_new_alerts"] += chosen["transfer"]["new_alerts"]
                    summary[prefix + "_transfer_suppressed"] += chosen["transfer"]["originally_suppressed"]
    summary = dict(summary, wall_seconds=time.perf_counter() - started, files=len(files), cap=a.cap,
                   baseline=a.baseline, transfer=a.transfer, transfer_cap=a.transfer_cap)
    json.dump({"summary": summary, "rows": rows}, open(a.out, "w"), indent=1, default=str)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
