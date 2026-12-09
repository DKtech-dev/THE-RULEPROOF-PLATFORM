"""E0-R (account C; R-C-5): strata and verdict comparison between two SigmaHQ snapshots.

Backward replication of E0 on SigmaHQ release r2026-07-01 against the frozen 9688134 (W8).
Aggregates only: no rule names, keys or witnesses are printed.

Strata, by file path under rules/windows/process_creation (fixed by registration R-C-5):
  (a) the file exists in both snapshots and its parsed `detection` mapping is identical
      (yaml.safe_load; metadata-only edits fall here). Verdicts must reproduce.
  (b) the file exists in both and its parsed `detection` differs.
  (c) the file exists in only one snapshot (split: only in the release / only in 9688134).
A file that fails to parse in either snapshot is its own category ("unparsable").

  python e0r_strata.py files --old DIR_RELEASE --new DIR_FROZEN
  python e0r_strata.py compare --old DIR_RELEASE --new DIR_FROZEN \
      --old-records E0R.jsonl --new-records V3.jsonl --out cmp.json

Compare: units are (rule file, tool, profile, domain). For (a), units decided in both runs
(ROBUST / EVADABLE / UNDETERMINED) must have the same verdict: a difference is a determinism
failure (blocker). Pairs involving TIMEOUT or ERROR are counted separately (budget and machine
dependent). For (b), the transition matrix old -> new, by the kind of detection change: which
field families differ (CommandLine values; image fields Image/OriginalFileName/ParentImage/
ParentCommandLine; other fields) and whether the condition changed. For (c), verdict counts.
"""
from __future__ import annotations

import argparse
import collections
import json
import os

import yaml

DECIDED = {"ROBUST", "EVADABLE", "UNDETERMINED"}
IMAGE = {"image", "originalfilename", "parentimage", "parentcommandline"}


def load_dir(d):
    out = {}
    for root, _, files in os.walk(d):
        for f in files:
            if f.endswith(".yml"):
                p = os.path.join(root, f)
                try:
                    docs = list(yaml.safe_load_all(open(p, encoding="utf-8")))
                    out[os.path.relpath(p, d)] = docs[0].get("detection") if docs and docs[0] else None
                except Exception:
                    out[os.path.relpath(p, d)] = "unparsable"
    return out


def change_kind(old, new):
    """Field families whose values differ, plus 'condition' if the condition changed."""
    kinds = set()
    if old.get("condition") != new.get("condition"):
        kinds.add("condition")
    for sel in set(old) | set(new):
        if sel == "condition":
            continue
        a, b = old.get(sel), new.get(sel)
        if a == b:
            continue

        def fields(x):
            res = collections.defaultdict(list)
            for item in (x if isinstance(x, list) else [x]):
                if isinstance(item, dict):
                    for k, v in item.items():
                        res[k.split("|")[0].lower()].append((k, json.dumps(v, sort_keys=True)))
                else:
                    res["<keywords>"].append(("", json.dumps(item, sort_keys=True)))
            return res
        fa, fb = fields(a), fields(b)
        for f in set(fa) | set(fb):
            if sorted(fa.get(f, [])) != sorted(fb.get(f, [])):
                kinds.add("CommandLine" if f == "commandline" else
                          "image fields" if f in IMAGE else "other fields")
    return "+".join(sorted(kinds)) or "reordering only"


def strata(old_dir, new_dir):
    old, new = load_dir(old_dir), load_dir(new_dir)
    st, kind = {}, {}
    for f in set(old) | set(new):
        if f not in new:
            st[f] = "c: only in release"
        elif f not in old:
            st[f] = "c: only in 9688134"
        elif "unparsable" in (old[f], new[f]):
            st[f] = "unparsable"
        elif old[f] == new[f]:
            st[f] = "a: detection identical"
        else:
            st[f] = "b: detection differs"
            kind[f] = change_kind(old[f] or {}, new[f] or {})
    return st, kind


def units(path):
    out = {}
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        for pr in r.get("profiles", []):
            for dom in ("trimmed", "all"):
                out[(os.path.basename(r["rule"]), r["tool"], pr["profile"], dom)] = \
                    (pr.get(dom) or {}).get("verdict")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("files", "compare"))
    ap.add_argument("--old", required=True)
    ap.add_argument("--new", required=True)
    ap.add_argument("--old-records")
    ap.add_argument("--new-records")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    st, kind = strata(a.old, a.new)
    files = {"files": dict(collections.Counter(st.values())),
             "b_change_kinds": dict(collections.Counter(kind.values()))}
    if a.cmd == "files":
        print(json.dumps(files, indent=1))
        return
    by_base = {os.path.basename(f): s for f, s in st.items()}
    kind_base = {os.path.basename(f): k for f, k in kind.items()}
    old_u, new_u = units(a.old_records), units(a.new_records)
    res = {"files": files, "units": {}, "a_reproduction": collections.Counter(),
           "b_transitions": collections.Counter(), "c_verdicts": collections.Counter(),
           "pairs": {}}
    for side, U in (("release", old_u), ("9688134", new_u)):
        res["pairs"][side] = len({k[:2] for k in U})
        res["units"][side] = len(U)
    for k in set(old_u) | set(new_u):
        s = by_base.get(k[0], "rule file not found")
        vo, vn = old_u.get(k), new_u.get(k)
        if s.startswith("a"):
            if vo is None or vn is None:
                res["a_reproduction"]["unit in one run only (" +
                                      ("release" if vn is None else "9688134") + ")"] += 1
            elif vo in DECIDED and vn in DECIDED:
                res["a_reproduction"][f"{k[3]}: " + ("same" if vo == vn else
                                                    f"DIFFERENT {vo}->{vn}")] += 1
            else:
                res["a_reproduction"][f"{k[3]}: involves TIMEOUT/ERROR {vo}->{vn}"] += 1
        elif s.startswith("b"):
            res["b_transitions"][f"{k[3]} | {kind_base[k[0]]} | {vo}->{vn}"] += 1
        else:
            res["c_verdicts"][f"{s} | {k[3]} | {vo if vn is None else vn}"] += 1
    for x in ("a_reproduction", "b_transitions", "c_verdicts"):
        res[x] = dict(sorted(res[x].items()))
    res["a_determinism_failures"] = sum(v for k, v in res["a_reproduction"].items()
                                        if "DIFFERENT" in k)
    json.dump(res, open(a.out, "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
