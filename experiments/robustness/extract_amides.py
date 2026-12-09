"""Extract AMIDES process-creation match/evasion events into the flat Sigma field model.

Reads an AMIDES checkout (GPL-3.0; not redistributed) and writes data/amides_matches.json and
data/amides_evasions.json. See ecs_to_sigma.py for the field mapping.

    python extract_amides.py --amides <amides>/data/sigma/events/windows/process_creation --out data/
"""
import argparse, glob, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ecs_to_sigma import map_event

ap = argparse.ArgumentParser()
ap.add_argument("--amides", required=True)
ap.add_argument("--out", default="data")
a = ap.parse_args()
matches, evasions = [], []
for p in sorted(glob.glob(os.path.join(a.amides, "*", "*.json"))):
    try:
        ev = map_event(json.load(open(p, encoding="utf-8")))
    except Exception:
        continue
    rec = {"rule_dir": os.path.basename(os.path.dirname(p)), "file": os.path.basename(p), "event": ev}
    (matches if "_Match_" in p else evasions if "_Evasion_" in p else []).append(rec) \
        if "_Match_" in p or "_Evasion_" in p else None
os.makedirs(a.out, exist_ok=True)
json.dump(matches, open(os.path.join(a.out, "amides_matches.json"), "w"))
json.dump(evasions, open(os.path.join(a.out, "amides_evasions.json"), "w"))
print(f"matches={len(matches)} evasions={len(evasions)}")
