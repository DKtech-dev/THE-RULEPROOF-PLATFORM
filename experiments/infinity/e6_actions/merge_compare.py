#!/usr/bin/env python3
"""E6-A2: merge the decrypted Actions shards and compare them with the local run.

  python merge_compare.py --shards DIR_WITH_shard-*/records.jsonl --local LOCAL.jsonl \
      --pairs pairs.jsonl --out merged.jsonl [--json summary.json]

- Coverage: per shard, the pairs expected (pairs.jsonl) against the pairs present.
- Merge: the Actions records (primary). For a missing shard, its pairs come from the local run
  and are flagged `source: local`.
- Agreement on every (detector, rule, title, tool, profile, domain) present in both runs:
  same decided verdict (ROBUST/EVADABLE/UNDETERMINED); decided vs TIMEOUT/ERROR; both
  TIMEOUT/ERROR. A decided-decided difference is a determinism failure.
Prints aggregates only (no rule names).
"""
import argparse, collections, json, os

DECIDED = {"ROBUST", "EVADABLE", "UNDETERMINED"}


def ident(r):
    return (r.get("detector"), r.get("rule"), r.get("title"), r.get("tool"))


def load(path):
    out = {}
    for l in open(path, encoding="utf-8"):
        l = l.strip()
        if not l:
            continue
        r = json.loads(l)
        out[ident(r)] = r                      # a later complete record wins (resume)
    return out


def units(r):
    for p in r.get("profiles", []):
        for dom in ("trimmed", "all"):
            if dom in p:
                yield (p["profile"], dom), p[dom].get("verdict", "ERROR")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shards", required=True)
    ap.add_argument("--local", required=True)
    ap.add_argument("--pairs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--json")
    a = ap.parse_args()
    pairs = [json.loads(l) for l in open(a.pairs, encoding="utf-8")]
    want = collections.defaultdict(set)
    for p in pairs:
        want[p["shard"]].add((p["rule"], p["title"], p["tool"]))
    act, cov = {}, {}
    for k in range(20):
        f = os.path.join(a.shards, f"shard-{k}", "records.jsonl")
        if not os.path.exists(f):
            cov[k] = {"expected_pairs": len(want[k]), "present_pairs": 0, "missing": True}
            continue
        recs = load(f)
        have = {i[1:] for i, r in recs.items() if "profiles" in r or r.get("status") != "decided"}
        cov[k] = {"expected_pairs": len(want[k]), "present_pairs": len(have & want[k]),
                  "records": len(recs), "missing": not want[k] <= have}
        act.update(recs)
    loc = load(a.local)
    merged, src = dict(act), collections.Counter()
    for k, c in cov.items():
        if c["missing"]:
            for i, r in loc.items():
                if i[1:] in want[k] and i not in act:
                    merged[i] = dict(r, source="local"); src["local"] += 1
    src["actions"] = len(act)
    with open(a.out, "w", encoding="utf-8") as fh:
        for r in merged.values():
            fh.write(json.dumps(r, ensure_ascii=True) + "\n")
    agree = collections.Counter()
    for i, ra in act.items():
        rl = loc.get(i)
        if rl is None or "profiles" not in rl or "profiles" not in ra:
            continue
        ul = dict(units(rl))
        for u, va in units(ra):
            if u not in ul:
                continue
            vl = ul[u]
            if va in DECIDED and vl in DECIDED:
                agree["decided_same" if va == vl else "decided_DIFFERENT"] += 1
            elif va in DECIDED or vl in DECIDED:
                agree["decided_vs_timeout_or_error"] += 1
            else:
                agree["both_timeout_or_error"] += 1
    status = collections.Counter(r.get("status") for r in merged.values())
    verdicts = collections.Counter()
    for r in merged.values():
        for (prof, dom), v in units(r):
            verdicts[f"{r.get('detector')}|{dom}|{v}"] += 1
    res = {"coverage": cov, "sources": dict(src), "status": dict(status),
           "agreement_with_local": dict(agree), "verdicts": dict(sorted(verdicts.items()))}
    print(json.dumps(res, indent=1))
    if a.json:
        json.dump(res, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
