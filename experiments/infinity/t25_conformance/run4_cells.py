#!/usr/bin/env python3
"""E12 run 4 (amendment A3): exact in-domain per-cell counts and the G1b check.

Reads res_<set>_<j>.json (v3) and res4_<set>_<j>.json (v4) under RUN_DIR/shard-*/ and prints,
per input set and model, the in-domain misses (`in_domain:over_ii=False`) per (tool, scenario),
for the in-scope scenarios (`all` = UI order, and single modifiers) and, apart, for
`all_model_order` (out of scope, L30). For v4 every in-scope in-D4 miss cell is listed with
its count, and every recorded in-scope in-D4 miss is classified:
  R-v4-1  the profile is one of makecab, adfind, extrac32, expand (L32) and the variant or a
          trace step contains U+0149 (ŉ);
  OTHER   anything else: a new defect, to be root-caused (G1b).
The G1b explicit cells (nslookup, ping, rpcping, expand; CharacterInsertion and `all`) are
printed separately. Aggregates only.

  python run4_cells.py RUN_DIR [--json out.json]
"""
import argparse, collections, glob, json, os

R41 = {"makecab", "adfind", "extrac32", "expand"}
G1B = {"nslookup", "ping", "rpcping", "expand"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("--json")
    a = ap.parse_args()
    res = {}
    for model, prefix in (("v3", "res"), ("v4", "res4")):
        for path in sorted(glob.glob(os.path.join(a.run_dir, "shard-*", f"{prefix}_*.json"))):
            st = os.path.basename(path)[len(prefix) + 1:-5].rsplit("_", 1)[0]
            d = json.load(open(path, encoding="utf-8"))
            o = res.setdefault(f"{st}|{model}", {"files": 0, "outputs": 0, "in_domain_outputs": 0,
                                                 "cells_in_scope": collections.Counter(),
                                                 "cells_model_order": collections.Counter(),
                                                 "in_scope_miss": 0, "model_order_miss": 0,
                                                 "g1b_cells": collections.Counter(),
                                                 "g1b_outputs": collections.Counter(),
                                                 "recorded_class": collections.Counter(),
                                                 "other_examples": []})
            o["files"] += 1
            c = d.get("counts", {})
            o["outputs"] += c.get("outputs", 0)
            o["in_domain_outputs"] += c.get("in_domain:over_ii=True", 0) + c.get("in_domain:over_ii=False", 0)
            for cell, v in d.get("by_tool_scenario", {}).items():
                tool, sc = cell.split("::", 1)
                n = v.get("in_domain:over_ii=False", 0)
                tot = v.get("in_domain:over_ii=True", 0) + n
                if tool in G1B and (sc in ("all", "CharacterInsertion")):
                    o["g1b_cells"][cell] += n
                    o["g1b_outputs"][cell] += tot
                if not n:
                    continue
                if sc == "all_model_order":
                    o["cells_model_order"][cell] += n; o["model_order_miss"] += n
                else:
                    o["cells_in_scope"][cell] += n; o["in_scope_miss"] += n
            for m in d.get("misses", []):
                if m.get("domain") != "in_domain" or m.get("result", {}).get("over_ii") is not False:
                    continue
                if m["scenario"] == "all_model_order":
                    continue
                txt = m.get("variant", "") + "".join(s for _, s in m.get("trace") or [])
                k = "R-v4-1" if (m["tool"] in R41 and "ŉ" in txt) else "OTHER"
                o["recorded_class"][k] += 1
                if k == "OTHER" and len(o["other_examples"]) < 30:
                    o["other_examples"].append({x: m.get(x) for x in ("id", "tool", "scenario", "original", "variant")})
    out = {}
    for key, o in sorted(res.items()):
        out[key] = {k: (dict(v) if isinstance(v, collections.Counter) else v) for k, v in o.items()}
        print("==", key, "files", o["files"], "outputs", o["outputs"], "in-domain outputs", o["in_domain_outputs"])
        print("   in-scope in-domain misses", o["in_scope_miss"], "in", len(o["cells_in_scope"]), "cells;",
              "model-order (L30)", o["model_order_miss"], "in", len(o["cells_model_order"]), "cells")
        tools = collections.Counter()
        for cell, n in o["cells_in_scope"].items():
            tools[cell.split("::")[0]] += n
        print("   in-scope misses by tool:", dict(tools.most_common()))
        if key.endswith("v4"):
            for cell, n in sorted(o["cells_in_scope"].items()):
                print("     cell", cell, n)
            print("   recorded in-scope misses by class:", dict(o["recorded_class"]))
            print("   G1b cells (misses / in-domain outputs):",
                  {c: f"{o['g1b_cells'][c]}/{o['g1b_outputs'][c]}" for c in sorted(o["g1b_outputs"])})
            for e in o["other_examples"][:5]:
                print("     OTHER", json.dumps(e, ensure_ascii=True)[:300])
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1, ensure_ascii=True)


if __name__ == "__main__":
    main()
