import json, sys, collections
d = json.load(open(sys.argv[1])); rows = d["rows"]
print("files", d["files"], "rules", d["rules"], "wall", round(d["wall_seconds"],1), "peakMB", d["peak_rss_kb_largest_worker"]//1024)
C = collections.Counter
print("ok", sum(r["ok"] for r in rows))
print("sat", C(r.get("satisfiable") for r in rows))
print("excl", C(r.get("exclusion_verdict") for r in rows))
print("timeout rows", sum(bool(r.get("timeout")) for r in rows))
w = sum(1 for r in rows for b in r.get("branches", []) if b["suppresses_hits"].get("witness_confirmed"))
cw = sum(1 for r in rows for b in r.get("branches", []) if b.get("evasion_witness_confirmed"))
print("branch SAT witnesses", w, "capability witnesses", cw)
secs = sorted(r.get("seconds_rule", 0) for r in rows if r["ok"])
print("p50 %.3f p95 %.3f p99 %.3f max %.2f" % (secs[len(secs)//2], secs[int(len(secs)*.95)], secs[int(len(secs)*.99)], secs[-1]))
