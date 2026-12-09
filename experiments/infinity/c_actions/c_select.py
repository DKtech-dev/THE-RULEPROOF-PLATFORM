#!/usr/bin/env python3
"""A-H (registry): pick one shard's units from the decrypted input bundle.
  c_select.py IN_DIR SHARD_ID WORK_DIR
ext-N: writes WORK/from.jsonl (the merged-E2 time-out lines of the shard's units);
ii-N:  writes WORK/units_0.jsonl and units_1.jsonl (alternate positions, ascending u2).
Writes counts to WORK/select.txt."""
import json, os, sys

inp, sid, w = sys.argv[1:4]
m = json.load(open(os.path.join(inp, "shards.json")))[sid]
if sid.startswith("ext-"):
    want = {json.dumps(k) for k in m}
    n = 0
    with open(os.path.join(w, "from.jsonl"), "w") as fo:
        for line in open(os.path.join(inp, "e2ext_from.jsonl")):
            if json.dumps(json.loads(line)["key"]) in want:
                fo.write(line if line.endswith("\n") else line + "\n"); n += 1
    msg = f"ext units {n} of {len(m)} listed"
else:
    for p in (0, 1):
        with open(os.path.join(w, f"units_{p}.jsonl"), "w") as fo:
            for k in m[p::2]:
                fo.write(json.dumps(k) + "\n")
    msg = f"ii units {len(m)} (process 0: {len(m[0::2])}, process 1: {len(m[1::2])})"
open(os.path.join(w, "select.txt"), "w").write(msg + "\n")
print(msg)
