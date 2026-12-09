"""R2-3 impact: compare OMEGA verdicts computed with the unsound multi-flip gadget (v2 partial
records) and with the fix (v3), on the (rule, tool, profile, domain) cells both contain. Only
counts and rule file names are written; no rule text.

  python compare_v2_v3.py V2.jsonl V3.jsonl OUT.json
"""
import collections
import json
import sys


def cells(path):
    out, hard = {}, {}
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        hard[(r["rule"], r["tool"])] = (r.get("hardening") or {}).get("p3")
        for p in r.get("profiles", []):
            for dom in ("all", "trimmed"):
                v = (p.get(dom) or {}).get("verdict")
                if v is not None:
                    out[(r["rule"], r["tool"], p["profile"], dom)] = v
    return out, hard


def main(v2, v3, dst):
    a, ha = cells(v2)
    b, hb = cells(v3)
    common = sorted(set(a) & set(b))
    trans = collections.Counter(f"{a[k]} -> {b[k]}" for k in common)
    changed = sorted({k[0] for k in common if a[k] != b[k]})
    pc = sorted(set(ha) & set(hb))
    p3 = collections.Counter(f"{ha[k]} -> {hb[k]}" for k in pc)
    res = {"cells_v2": len(a), "cells_v3": len(b), "common_cells": len(common),
           "common_pairs": len({k[:2] for k in common}),
           "verdict_transitions": dict(trans), "rules_with_changed_verdicts": changed,
           "hardening_p3_transitions": dict(p3),
           "rules_with_changed_p3": sorted({k[0] for k in pc if ha[k] != hb[k]})}
    json.dump(res, open(dst, "w"), indent=1, sort_keys=True)
    print(json.dumps(res, indent=1, sort_keys=True))


if __name__ == "__main__":
    main(*sys.argv[1:4])
