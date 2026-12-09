"""E7: replay SigmaHQ Windows rules over public attack recordings.

Each recording (one EVTX file of EVTX-ATTACK-SAMPLES, or one OTRF Security-Datasets archive) is
one attack. Events are routed to rules by logsource, following SigmaHQ's Windows conventions:
Sysmon event IDs map to categories, PowerShell event IDs to ps_* categories, and other channels to
services. Security 4688 is not mapped to process_creation, because those rules use Sysmon field
names and would need a field-mapping pipeline.

For each recording the experiment reports which rules fire. For each firing rule that has
exclusions it builds the telemetry-free repair candidates, checks the three whole-rule proofs, and
replays the events that rule caught. A proven candidate must still catch every one of them.
Usage: exp_attack_detection.py <sigma_repo> <dataset_dir> <out.json> --format evtx|otrf [--workers N]
"""
import argparse
import glob
import importlib.util
import io
import json
import os
import sys
import time
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from ruleproof import analyses, clear_caches, matcher, repair  # noqa: E402
from ruleproof.limits import WallTimeout, wall_limit  # noqa: E402
from ruleproof.profiles import ProfileError, profile_for  # noqa: E402
from ruleproof.sigma import compile_rule, load_rules  # noqa: E402
from ruleproof.structure import exclusion_only_ids  # noqa: E402

_spec = importlib.util.spec_from_file_location("e2", os.path.join(HERE, "exp_regression_events.py"))
E2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(E2)

SYSMON = "Microsoft-Windows-Sysmon/Operational"
SYSMON_CATEGORY = {1: ["process_creation"], 2: ["file_change"], 3: ["network_connection"], 5: ["process_termination"],
                   6: ["driver_load"], 7: ["image_load"], 8: ["create_remote_thread"], 9: ["raw_access_thread"],
                   10: ["process_access"], 11: ["file_event"], 12: ["registry_event"], 13: ["registry_set", "registry_event"],
                   14: ["registry_rename", "registry_event"], 15: ["create_stream_hash"], 17: ["pipe_created"],
                   18: ["pipe_created"], 19: ["wmi_event"], 20: ["wmi_event"], 21: ["wmi_event"], 22: ["dns_query"],
                   23: ["file_delete"], 25: ["process_tampering"], 26: ["file_delete", "file_delete_detected"]}
SERVICE_CHANNEL = {
    "security": "Security", "system": "System", "application": "Application", "sysmon": SYSMON,
    "powershell": "Microsoft-Windows-PowerShell/Operational", "powershell-classic": "Windows PowerShell",
    "taskscheduler": "Microsoft-Windows-TaskScheduler/Operational",
    "wmi": "Microsoft-Windows-WMI-Activity/Operational",
    "windefend": "Microsoft-Windows-Windows Defender/Operational",
    "bits-client": "Microsoft-Windows-Bits-Client/Operational",
    "firewall-as": "Microsoft-Windows-Windows Firewall With Advanced Security/Firewall",
    "ntlm": "Microsoft-Windows-NTLM/Operational", "dns-server": "DNS Server",
    "terminalservices-localsessionmanager": "Microsoft-Windows-TerminalServices-LocalSessionManager/Operational",
    "codeintegrity-operational": "Microsoft-Windows-CodeIntegrity/Operational",
    "smbclient-security": "Microsoft-Windows-SmbClient/Security",
    "driver-framework": "Microsoft-Windows-DriverFrameworks-UserMode/Operational",
    "msexchange-management": "MSExchange Management", "printservice-admin": "Microsoft-Windows-PrintService/Admin",
    "printservice-operational": "Microsoft-Windows-PrintService/Operational",
    "openssh": "OpenSSH/Operational", "dhcp": "Microsoft-Windows-DHCP-Server/Operational",
    "applocker": "Microsoft-Windows-AppLocker/EXE and DLL",
}
POWERSHELL_CATEGORY = {("Microsoft-Windows-PowerShell/Operational", 4104): "ps_script",
                       ("Microsoft-Windows-PowerShell/Operational", 4103): "ps_module",
                       ("Windows PowerShell", 400): "ps_classic_start",
                       ("Windows PowerShell", 600): "ps_classic_provider_start"}
RULES = []
BY_KEY = defaultdict(list)
CANDIDATES = {}


def route(event):
    channel, keys = event.get("Channel"), set()
    try:
        eid = int(event.get("EventID"))
    except (TypeError, ValueError):
        eid = None
    if channel == SYSMON:
        keys.update(("category", c) for c in SYSMON_CATEGORY.get(eid, []))
        if eid == 12:
            keys.add(("category", {"CreateKey": "registry_add", "DeleteKey": "registry_delete"}.get(event.get("EventType"), "registry_add")))
    if (channel, eid) in POWERSHELL_CATEGORY:
        keys.add(("category", POWERSHELL_CATEGORY[(channel, eid)]))
    keys.update(("service", s) for s, c in SERVICE_CHANNEL.items() if c == channel)
    return keys


def _init(repo):
    for f in sorted(glob.glob(os.path.join(repo, "rules*", "windows", "**", "*.yml"), recursive=True)):
        for rule in load_rules(f):
            ls = rule.logsource if isinstance(rule.logsource, dict) else {}
            if not rule.ok or ls.get("product") != "windows":
                continue
            key = ("category", ls["category"]) if ls.get("category") else ("service", ls.get("service"))
            RULES.append((key, rule))
            BY_KEY[key].append(rule)


def _load_evtx(path):
    import evtx
    events = []
    for record in evtx.PyEvtxParser(path).records_json():
        try:
            raw = json.loads(record["data"])
        except (KeyError, ValueError):
            continue
        event = E2.flatten(raw)
        system = raw.get("Event", {}).get("System", {}) or {}
        event["EventType"] = event.get("EventType")
        event["Channel"] = system.get("Channel")
        events.append({k: v for k, v in event.items() if v is not None})
    return events


def _load_otrf(path):
    events = []
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if not name.endswith(".json"):
                continue
            for line in io.TextIOWrapper(archive.open(name), encoding="utf-8", errors="replace"):
                line = line.strip()
                if not line:
                    continue
                try:
                    raw = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(raw, dict):
                    continue
                event = E2.flatten(raw) if "Event" in raw else dict(raw)
                event.setdefault("Channel", raw.get("Channel"))
                if "EventTypeOrignal" in raw:          # NXLog keeps Sysmon's EventType under this name
                    event["EventType"] = raw["EventTypeOrignal"]
                events.append({k: v for k, v in event.items() if isinstance(k, str) and v is not None
                               and not isinstance(v, (dict, list))})
    return events


def one(args):
    path, fmt = args
    started = time.perf_counter()
    try:
        events = _load_evtx(path) if fmt == "evtx" else _load_otrf(path)
    except Exception as exc:  # noqa: BLE001 - a corrupt sample is reported, not fatal
        return {"file": path, "error": f"{type(exc).__name__}: {exc}"[:200]}
    routed = [route(e) for e in events]
    fired, undecided = defaultdict(list), 0
    for event, keys in zip(events, routed):
        for rule in (r for key in keys for r in BY_KEY.get(key, ())):
            if True:
                verdict = matcher.evaluate(rule.doc, event)
                if verdict is True:
                    fired[rule.rid].append(event)
                elif verdict is None:
                    undecided += 1
    row = {"file": os.path.relpath(path), "events": len(events), "routed_events": sum(bool(k) for k in routed),
           "channels": dict(Counter(e.get("Channel") for e in events).most_common(4)),
           "rules_fired": sorted(fired), "alerts": sum(len(v) for v in fired.values()), "undecided": undecided,
           "repairs": []}
    by_id = {rule.rid: rule for _, rule in RULES}
    for rid, caught in fired.items():
        rule = by_id[rid]
        if not exclusion_only_ids(rule):
            continue
        try:
            with wall_limit(60):
                if rid not in CANDIDATES:
                    built = []
                    anchored = repair._anchor_candidate(rule)
                    if anchored:
                        built.append(("anchor", anchored[0]))
                    try:
                        base = analyses.exclusions(rule)
                        carve = repair._carve_candidate(rule, base, profile_for(rule), {})
                        if carve:
                            built.append(("carve-out", carve[0]))
                    except (ProfileError, ValueError):
                        pass
                    entries = []
                    for cid, doc in built:
                        cand = compile_rule(doc, rule.path)
                        entries.append((cid, cand, bool(repair.prove(rule, cand, {}).get("proven"))))
                    CANDIDATES[rid] = entries        # stored only when complete
                    clear_caches()            # automata from the proofs are not needed again
                for cid, cand, proven in CANDIDATES[rid]:
                    kept = sum(matcher.evaluate(cand.doc, e) is True for e in caught)
                    row["repairs"].append({"rule": rid, "candidate": cid, "proven": proven,
                                           "caught": len(caught), "still_caught": kept})
        except WallTimeout:
            row["repairs"].append({"rule": rid, "timeout": True})
        except Exception as exc:  # noqa: BLE001 - one rule's failure must not lose the recording
            row["repairs"].append({"rule": rid, "timeout": True, "error": f"{type(exc).__name__}: {exc}"[:160]})
    row["seconds"] = time.perf_counter() - started
    clear_caches()
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo"); ap.add_argument("dataset"); ap.add_argument("out")
    ap.add_argument("--format", choices=("evtx", "otrf"), required=True)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    pattern = "*.evtx" if a.format == "evtx" else "*.zip"
    files = sorted(glob.glob(os.path.join(a.dataset, "**", pattern), recursive=True))
    started = time.perf_counter()
    with ProcessPoolExecutor(a.workers, initializer=_init, initargs=(a.repo,)) as ex:
        rows = list(ex.map(one, [(f, a.format) for f in files], chunksize=2))
    ok = [r for r in rows if "error" not in r]
    routed = [r for r in ok if r["routed_events"]]
    repairs = [x for r in ok for x in r["repairs"] if "timeout" not in x]
    proven = [x for x in repairs if x["proven"]]
    summary = {"recordings": len(rows), "unreadable": len(rows) - len(ok), "events": sum(r["events"] for r in ok),
               "recordings_with_routable_events": len(routed),
               "routable_recordings_detected": sum(bool(r["rules_fired"]) for r in routed),
               "distinct_rules_fired": len({rid for r in ok for rid in r["rules_fired"]}),
               "alerts": sum(r["alerts"] for r in ok), "undecided_evaluations": sum(r["undecided"] for r in ok),
               "repair_checks": len(repairs), "proven_repair_checks": len(proven),
               "proven_repairs_missing_an_attack_event": sum(x["still_caught"] < x["caught"] for x in proven),
               "unproven_repairs_missing_an_attack_event": sum(x["still_caught"] < x["caught"] for x in repairs if not x["proven"]),
               "attack_events_rechecked": sum(x["caught"] for x in proven),
               "wall_seconds": time.perf_counter() - started}
    json.dump({"summary": summary, "rows": rows}, open(a.out, "w"), indent=1, default=str)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
