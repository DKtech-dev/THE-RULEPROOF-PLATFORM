"""Convert an EVTX file to flattened JSONL events (EventData + selected System fields).
Sysmon EventIDs are tagged with the Sigma logsource category they correspond to.
Usage: evtx_to_jsonl.py <in.evtx> <out.jsonl.gz> [--max N]"""
import json, gzip, argparse
import evtx

SYSMON_CAT = {1: "process_creation", 2: "file_change", 3: "network_connection", 5: "process_termination",
              6: "driver_load", 7: "image_load", 8: "create_remote_thread", 9: "raw_access_thread",
              10: "process_access", 11: "file_event", 12: "registry_add", 13: "registry_set",
              14: "registry_rename", 15: "create_stream_hash", 17: "pipe_created", 18: "pipe_created",
              22: "dns_query", 23: "file_delete", 25: "process_tampering", 26: "file_delete_detected"}


def flatten(rec):
    ev = rec.get("Event", {})
    sysd = ev.get("System", {}) or {}
    out = {}
    data = ev.get("EventData") or {}
    if isinstance(data, dict):
        for k, v in data.items():
            if k.startswith("#"):
                continue
            out[k] = v if not isinstance(v, (dict, list)) else json.dumps(v)
    eid = sysd.get("EventID")
    if isinstance(eid, dict):
        eid = eid.get("#text")
    out["EventID"] = eid
    out["Channel"] = sysd.get("Channel")
    prov = (sysd.get("Provider") or {}).get("#attributes", {})
    out["Provider_Name"] = prov.get("Name")
    out["Computer"] = sysd.get("Computer")
    if out.get("Provider_Name") == "Microsoft-Windows-Sysmon":
        try:
            out["_category"] = SYSMON_CAT.get(int(eid))
        except (TypeError, ValueError):
            pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inp"); ap.add_argument("out"); ap.add_argument("--max", type=int, default=0)
    a = ap.parse_args()
    p = evtx.PyEvtxParser(a.inp)
    n = 0
    with gzip.open(a.out, "wt", encoding="utf-8") as fh:
        for r in p.records_json():
            try:
                rec = json.loads(r["data"])
            except Exception:
                continue
            fh.write(json.dumps(flatten(rec)) + "\n")
            n += 1
            if a.max and n >= a.max:
                break
    print(n, "events")


if __name__ == "__main__":
    main()
