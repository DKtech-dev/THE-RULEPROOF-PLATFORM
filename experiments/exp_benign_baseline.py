"""E3: replay SigmaHQ Windows Sysmon rules over a real benign Windows 11 Sysmon baseline.

Measures, per rule (reference matcher, no solver needed):
  alerts         events the full rule fires on (benign false positives on this host)
  shadow_hits    events the rule WITHOUT its exclusions would fire on
  suppressed     shadow hits removed by exclusions; per exclusion-only identifier, how many it removed
Then, for exclusions that are load-bearing (suppress real benign events) AND proven evadable
by a low-privilege attacker (E1 verdict EVADABLE_FREE/UNPRIV), runs evidence-guided hardening
on the first half of the time-ordered events (train) and measures on the second half (test):
  retained       share of the original test suppressions the hardened rule still suppresses
  new_alerts     test events the hardened rule fires on that the original did not
Every accepted rewrite carries a solver proof that it loses no detection (for ALL events).

Category -> Sysmon EventID mapping follows SigmaHQ's Sysmon conventions (stated in the docs).
Large categories are stride-sampled to --cap events, preserving time order.
Usage: exp_benign_baseline.py <sigma_rules_dir> <baseline.jsonl.gz> <corpus_rules.json> <out.json>"""
import sys, os, glob, gzip, json, time, argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from ruleproof.sigma import load_rules
from ruleproof import matcher
from ruleproof import analyses as A
from ruleproof.structure import exclusion_only_ids
from ruleproof.limits import WallTimeout, wall_limit

CAT_EIDS = {
    "process_creation": {1}, "file_change": {2}, "network_connection": {3}, "process_termination": {5},
    "driver_load": {6}, "image_load": {7}, "create_remote_thread": {8}, "raw_access_thread": {9},
    "process_access": {10}, "file_event": {11}, "registry_add": {12}, "registry_delete": {12},
    "registry_set": {13}, "registry_rename": {14}, "registry_event": {12, 13, 14},
    "create_stream_hash": {15}, "pipe_created": {17, 18}, "wmi_event": {19, 20, 21},
    "dns_query": {22}, "file_delete": {23, 26}, "file_delete_detected": {26}, "process_tampering": {25},
}
EVENTTYPE = {"registry_add": "CreateKey", "registry_delete": "DeleteKey"}

POOLS = None
VERDICTS = None
RULE_SECONDS = 30


def load_pools(path, cap):
    by_eid = defaultdict(list)
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            e = json.loads(line)
            try:
                eid = int(e.get("EventID"))
            except (TypeError, ValueError):
                continue
            by_eid[eid].append(line)
    total = {k: len(v) for k, v in by_eid.items()}
    pools = {}
    for eid, lines in by_eid.items():
        if cap and len(lines) > cap:
            step = len(lines) / cap
            lines = [lines[int(i * step)] for i in range(cap)]
        pools[eid] = [json.loads(l) for l in lines]
    return pools, total


def events_for(cat):
    evs = []
    for eid in sorted(CAT_EIDS[cat]):
        evs.extend(POOLS.get(eid, []))
    if cat in EVENTTYPE:
        evs = [e for e in evs if e.get("EventType") == EVENTTYPE[cat]]
    evs.sort(key=lambda e: e.get("UtcTime") or "")
    return evs


def _init(pools, verdicts, seconds):
    global POOLS, VERDICTS, RULE_SECONDS
    POOLS, VERDICTS, RULE_SECONDS = pools, verdicts, seconds


def replay_bounded(path):
    try:
        with wall_limit(RULE_SECONDS):
            return replay(path)
    except WallTimeout:
        return [{"path": path, "timeout": True}]


def replay(path):
    rows = []
    for r in load_rules(path):
        ls = r.logsource if isinstance(r.logsource, dict) else {}
        cat = ls.get("category")
        if str(ls.get("product")) != "windows" or ls.get("service") or cat not in CAT_EIDS:
            continue
        evs = events_for(cat)
        row = {"path": path, "id": r.rid, "title": r.title, "category": cat, "events": len(evs),
               "level": (r.doc or {}).get("level"), "compiled": r.ok}
        if not evs:
            rows.append(row)
            continue
        alerts = shadow = und = 0
        supp_by_id = defaultdict(int)
        excl_ids = sorted(exclusion_only_ids(r)) if r.ok else []
        det = (r.doc or {}).get("detection") or {}
        suppressed_events = []
        alert_samples = []
        half = len(evs) // 2
        for idx, e in enumerate(evs):
            full = matcher.evaluate(r.doc, e)
            if full is None:
                und += 1
                continue
            if full:
                alerts += 1
                if len(alert_samples) < 3:
                    alert_samples.append({k: e.get(k) for k in ("Image", "TargetObject", "TargetFilename",
                                                                 "ImageLoaded", "CommandLine") if e.get(k)})
                continue
            if excl_ids and matcher.evaluate(r.doc, e, shadow=True):
                shadow += 1
                suppressed_events.append((idx, e))
                for i in excl_ids:
                    if matcher._safe_search(e, det[i]):
                        supp_by_id[i] += 1
        row.update({"alerts": alerts, "undecided": und, "suppressed": shadow,
                    "suppressed_by_identifier": dict(supp_by_id), "alert_samples": alert_samples})
        v = VERDICTS.get(r.rid)
        row["e1_exclusion_verdict"] = v
        # evidence-guided hardening on load-bearing, low-privilege-evadable exclusions
        if r.ok and shadow and v in ("EVADABLE_FREE", "EVADABLE_UNPRIV"):
            train, test = evs[:half], evs[half:]
            train_supp = [e for i, e in suppressed_events if i < half]
            h = A.harden_from_evidence(r, train_supp)
            rep = {"train_events": len(train), "train_suppressed": len(train_supp),
                   "accepted": h.get("accepted"), "why": h.get("why"),
                   "no_lost_detections": h.get("no_lost_detections"),
                   "verdict_before": h.get("exclusion_verdict_before"),
                   "verdict_after": h.get("exclusion_verdict_after"), "changes": h.get("changes")}
            if h.get("accepted"):
                nd = h["hardened_rule"]
                o_supp = kept = new_alerts = 0
                for e in test:
                    o = matcher.evaluate(r.doc, e)
                    n = matcher.evaluate(nd, e)
                    if o is False and n is True:
                        new_alerts += 1
                    if o is False and matcher.evaluate(r.doc, e, shadow=True):
                        o_supp += 1
                        if n is False:
                            kept += 1
                rep.update({"test_events": len(test), "test_suppressed_orig": o_supp,
                            "test_suppressed_kept": kept, "test_new_alerts": new_alerts,
                            "hardened_rule": nd})
            row["evidence_hardening"] = rep
        rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rules"); ap.add_argument("baseline"); ap.add_argument("corpus"); ap.add_argument("out")
    ap.add_argument("--cap", type=int, default=100_000); ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--rule-seconds", type=int, default=30)
    a = ap.parse_args()
    if a.rule_seconds < 1 or a.workers < 1 or a.cap < 0:
        ap.error("rule-seconds and workers must be positive and cap must be nonnegative")
    t0 = time.perf_counter()
    pools, total = load_pools(a.baseline, a.cap)
    corpus = json.load(open(a.corpus))
    verdicts = {r["id"]: r.get("exclusion_verdict") for r in corpus["rows"] if r.get("id")}
    files = sorted(glob.glob(os.path.join(a.rules, "windows", "**", "*.yml"), recursive=True))
    rows = []
    with ProcessPoolExecutor(a.workers, initializer=_init, initargs=(pools, verdicts, a.rule_seconds)) as ex:
        for count, res in enumerate(ex.map(replay_bounded, files, chunksize=4), 1):
            rows.extend(res)
            if count % 500 == 0:
                print(f"{count}/{len(files)} files", flush=True)
    ev = [r for r in rows if r.get("events")]
    hard = [r["evidence_hardening"] for r in ev if "evidence_hardening" in r]
    acc = [h for h in hard if h.get("accepted")]
    so = sum(h.get("test_suppressed_orig", 0) for h in acc)
    sk = sum(h.get("test_suppressed_kept", 0) for h in acc)
    summary = {
        "files_considered": len(files),
        "timeouts": sum(bool(row.get("timeout")) for row in rows),
        "rule_seconds": a.rule_seconds,
        "rules_replayed": len(ev),
        "rules_alerting_on_benign": sum(1 for r in ev if r.get("alerts")),
        "total_benign_alerts": sum(r.get("alerts", 0) for r in ev),
        "rules_with_load_bearing_exclusions": sum(1 for r in ev if r.get("suppressed")),
        "load_bearing_and_evadable_low_priv": len(hard),
        "hardening_accepted_with_proof": len(acc),
        "verdict_transitions": sorted({f'{h.get("verdict_before")}->{h.get("verdict_after")}' for h in acc}),
        "test_suppressions_kept": f"{sk}/{so}",
        "test_new_alerts_total": sum(h.get("test_new_alerts", 0) for h in acc),
        "events_total_by_eid": total, "cap_per_eid": a.cap,
        "wall_seconds": time.perf_counter() - t0,
    }
    json.dump({"summary": summary, "rows": rows}, open(a.out, "w"), default=str, indent=1)
    print(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    main()
