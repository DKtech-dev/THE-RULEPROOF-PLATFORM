#!/usr/bin/env python3
"""E15 analysis: minimal-mechanism census (account C; registry "E15: minimal-mechanism census",
af9cd36; A's request of 2026-12-07 05:16 and 05:23 UTC). Written and committed before any E15
record exists (the E15 workflow run was still queued when this was written). Aggregates only:
no key, rule name or witness is printed. An optional --units-out file holds the per-unit table
and is private (R39); never publish it.

Inputs
  --records DIR   the decrypted E15 records (every *.jsonl below DIR; lines without `key` and
                  `modifier` are skipped and counted).
  --v3 FILE       the v3 E0 records (full-attacker verdicts; SHA-256 a2c61b3a... expected).
  --rules DIR --models DIR
                  rebuild the registered decision list exactly as e15_single.py does (frozen
                  code, called only). The list is the denominator: a decision without a record is
                  "no record", never dropped. Its SHA-256 prefix must be d238eb2b72a7c7c3 and its
                  length 2,995; a mismatch is reported as a problem.

Decision outcome (one per (unit, modifier)): the record's verdict (ROBUST, EVADABLE,
UNDETERMINED, TIMEOUT, ERROR, OUT_OF_DOMAIN, NOT_STARTED), "no record", or "CONFLICT" when the
same decision has records with different verdicts. UNDETERMINED is split by reason into memory
("state explosion"/memory) and refinement ("spurious counterexamples"); ERROR with reason
MemoryError is reported as memory.

Full-attacker class of a unit (v3 trimmed verdict): EVADABLE, ROBUST, or undecided
(UNDETERMINED, TIMEOUT, ERROR).

Per unit, S(u) = the modifiers m with outcome EVADABLE under {m}. Unit classes (registered):
  full EVADABLE:  "single modifier suffices"  if S(u) is non-empty;
                  "combination needed"        if every single-modifier decision is ROBUST;
                  "unresolved"                otherwise (split: some OUT_OF_DOMAIN decision /
                                              some undecided or missing decision).
  full ROBUST:    "ROBUST under every single modifier", "MONOTONICITY VIOLATION" (S(u)
                  non-empty: blocker), or "single-modifier decisions not all decided".
  full undecided: "newly decided EVADABLE (monotonicity)" if S(u) is non-empty, else
                  "still undecided". These units are never relabelled in E0's records.
EVADABLE counts use the verdict; the replay status of every EVADABLE decision is reported, and
every headline count is repeated with only replay-CONFIRMED decisions as a sensitivity row.

Measures (counts on a census; no intervals):
  - per modifier: decisions, outcome counts, units and rules where m applies, units and rules
    evaded by m alone, units where m is the only sufficient modifier;
  - the unit classes by full-attacker class, and by L29 sub-stratum (CommandLine field /
    keyword selection only);
  - the shares of the full-EVADABLE units evaded by one modifier alone and needing a
    combination, with rule-level counts (rules with some unit evaded by one modifier, rules with
    some unit needing a combination, rules whose every full-EVADABLE unit needs a combination);
  - the distribution of |S(u)| and of the sufficient sets (modifier names only);
  - the undecided units resolved by monotonicity (units, rules, modifiers);
  - the monotonicity check: decisions EVADABLE under {m} on units ROBUST under the full
    attacker (each one is a blocker);
  - the registered prediction: the share of full-EVADABLE units with QuoteInsertion or
    RandomCase in S(u).

  python analyse.py --records DIR --v3 V3.jsonl --rules DIR --models DIR --out e15.json \
      [--units-out PRIVATE.jsonl]
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..")
for p in ("src", "experiments/robustness", "experiments/infinity"):
    sys.path.insert(0, os.path.join(ROOT, p))

LIST_SHA_PREFIX = "d238eb2b72a7c7c3"
LIST_LEN = 2995
V3_SHA_PREFIX = "a2c61b3a"
UNDECIDED = {"UNDETERMINED", "TIMEOUT", "ERROR"}
PREDICTION = ("QuoteInsertion", "RandomCase")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def decision_list(rules, models):
    """The registered list, rebuilt as e15_single.py builds it (frozen code, called only)."""
    from ruleproof import argfuscator as af
    import exp_universal as eu
    from stratify_l29 import has_cmdline_atom
    af.set_enabled("all")
    eu._load(models, rules, None)
    alld, sub = [], {}
    for path, title, tool, nprof in eu.tasks(models, rules):
        if not has_cmdline_atom(path):
            continue
        for q in eu.G["models"][tool]:
            key = [os.path.basename(path), title or "", tool, int(q.index), "trimmed"]
            for name, p in q.ordered():
                if q._uses(name, p):
                    alld.append((key, name))
        sub[os.path.basename(path)] = l29_substratum(path)
    alld.sort(key=lambda d: json.dumps([d[0], d[1]]))
    sha = hashlib.sha256(json.dumps([[d[0], d[1]] for d in alld]).encode()).hexdigest()
    return [(tuple(k), m) for k, m in alld], sha, sub


def l29_substratum(rule_path):
    """'CommandLine field' if some selection names CommandLine, else 'keyword selection only'."""
    import yaml
    with open(rule_path, encoding="utf-8") as f:
        docs = [d for d in yaml.safe_load_all(f) if isinstance(d, dict)]
    for d in docs:
        for name, sel in (d.get("detection") or {}).items():
            if name == "condition":
                continue
            for m in (sel if isinstance(sel, list) else [sel]):
                if isinstance(m, dict) and any(str(k).split("|")[0] == "CommandLine" for k in m):
                    return "CommandLine field"
    return "keyword selection only"


def outcome_label(rec):
    v = rec.get("verdict") or "no verdict"
    reason = (rec.get("reason") or "").lower()
    if v == "UNDETERMINED":
        if "state explosion" in reason or "memory" in reason:
            return "UNDETERMINED (memory)"
        if "spurious" in reason:
            return "UNDETERMINED (refinement)"
        return "UNDETERMINED (other)"
    if v == "ERROR" and "memoryerror" in reason:
        return "ERROR (memory)"
    return v


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--v3", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--units-out")
    a = ap.parse_args(argv)
    problems = []

    expected, list_sha, sub = decision_list(a.rules, a.models)
    if not list_sha.startswith(LIST_SHA_PREFIX) or len(expected) != LIST_LEN:
        problems.append(f"decision list differs from the registration: {len(expected)} decisions, "
                        f"sha256 {list_sha[:16]}")
    expset = set(expected)

    v3sha = sha256_file(a.v3)
    if not v3sha.startswith(V3_SHA_PREFIX):
        problems.append(f"v3 records sha256 {v3sha[:16]} is not the registered a2c61b3a...")
    full = {}
    for line in open(a.v3, encoding="utf-8"):
        r = json.loads(line)
        for pr in r.get("profiles", []):
            full[(r["rule"], r["title"] or "", r["tool"], int(pr["profile"]), "trimmed")] = \
                (pr.get("trimmed") or {}).get("verdict")

    recs = collections.defaultdict(list)
    files = skipped = unexpected = 0
    for root, _, fs in os.walk(a.records):
        for fn in sorted(fs):
            if not fn.endswith(".jsonl"):
                continue
            files += 1
            for line in open(os.path.join(root, fn), encoding="utf-8"):
                try:
                    r = json.loads(line)
                except ValueError:
                    skipped += 1
                    continue
                if not isinstance(r, dict) or "key" not in r or "modifier" not in r:
                    skipped += 1
                    continue
                d = (tuple(r["key"]), r["modifier"])
                if d not in expset:
                    unexpected += 1
                    continue
                recs[d].append(r)
    if unexpected:
        problems.append(f"{unexpected} records name a decision outside the registered list")

    dec = {}
    dup = collections.Counter()
    for d in expected:
        rs = recs.get(d, [])
        if not rs:
            dec[d] = ({"verdict": "no record"}, "no record")
            continue
        if len(rs) > 1:
            same = len({json.dumps([x.get("verdict"), x.get("reason")]) for x in rs}) == 1
            dup["identical duplicates" if same else "CONFLICTING duplicates"] += 1
            if not same:
                dec[d] = ({"verdict": "CONFLICT"}, "CONFLICT")
                continue
        dec[d] = (rs[0], outcome_label(rs[0]))
    if dup["CONFLICTING duplicates"]:
        problems.append(f"{dup['CONFLICTING duplicates']} decisions have conflicting records")

    units = collections.defaultdict(dict)
    for (k, m), (r, lab) in dec.items():
        units[k][m] = (r, lab)

    def fclass(k):
        v = full.get(k)
        if v is None:
            return "no v3 record"
        return "undecided" if v in UNDECIDED else v

    missing_v3 = sum(1 for k in units if k not in full)
    if missing_v3:
        problems.append(f"{missing_v3} units have no v3 trimmed record")

    def unit_class(k, confirmed_only=False):
        ds = units[k]

        def evades(r, lab):
            return lab == "EVADABLE" and (not confirmed_only or r.get("replay") == "CONFIRMED")
        S = sorted(m for m, (r, lab) in ds.items() if evades(r, lab))
        fc = fclass(k)
        labs = [lab for _, lab in ds.values()]
        if fc == "EVADABLE":
            if S:
                c = "single modifier suffices"
            elif labs and all(x == "ROBUST" for x in labs):
                c = "combination needed"
            elif "OUT_OF_DOMAIN" in labs:
                c = "unresolved (some OUT_OF_DOMAIN decision)"
            else:
                c = "unresolved (some undecided or missing decision)"
        elif fc == "ROBUST":
            if S:
                c = "MONOTONICITY VIOLATION"
            elif all(x == "ROBUST" for x in labs):
                c = "ROBUST under every single modifier"
            else:
                c = "single-modifier decisions not all decided"
        elif fc == "undecided":
            c = "newly decided EVADABLE (monotonicity)" if S else "still undecided"
        else:
            c = "no v3 record"
        return S, c

    out = {"inputs": {"decision_list_sha256": list_sha, "decisions": len(expected),
                      "units": len(units), "v3_sha256": v3sha, "record_files": files,
                      "skipped_lines": skipped, "unexpected_records": unexpected,
                      "duplicates": dict(dup)}}
    out["full_attacker_units"] = dict(collections.Counter(fclass(k) for k in units))
    out["l29_substratum_units"] = dict(collections.Counter(sub.get(k[0], "?") for k in units))
    out["decision_outcomes"] = dict(collections.Counter(lab for _, lab in dec.values()))
    out["decision_outcomes_by_full_class"] = {
        fc: dict(collections.Counter(lab for (k, _), (_, lab) in dec.items() if fclass(k) == fc))
        for fc in sorted({fclass(k) for k in units})}
    out["evadable_replay_status"] = dict(collections.Counter(
        str(r.get("replay")) for r, lab in dec.values() if lab == "EVADABLE"))

    for variant, conf in (("all EVADABLE verdicts", False), ("replay CONFIRMED only", True)):
        cls, Ssets = {}, {}
        for k in units:
            Ssets[k], cls[k] = unit_class(k, conf)
        res = {}
        res["unit_classes_by_full_class"] = {
            fc: dict(collections.Counter(cls[k] for k in units if fclass(k) == fc))
            for fc in sorted({fclass(k) for k in units})}
        res["unit_classes_by_l29_substratum"] = {
            s: dict(collections.Counter(cls[k] for k in units if sub.get(k[0]) == s))
            for s in sorted({sub.get(k[0], "?") for k in units})}
        E = [k for k in units if fclass(k) == "EVADABLE"]
        nE = len(E)
        single = [k for k in E if cls[k] == "single modifier suffices"]
        comb = [k for k in E if cls[k] == "combination needed"]
        rulesE = {k[0] for k in E}
        rules_single = {k[0] for k in single}
        rules_comb = {k[0] for k in comb}
        rules_all_comb = {r for r in rulesE
                          if all(cls[k] == "combination needed" for k in E if k[0] == r)}
        res["full_evadable"] = {
            "units": nE, "single modifier suffices": len(single),
            "combination needed": len(comb), "unresolved": nE - len(single) - len(comb),
            "share single": round(len(single) / nE, 4) if nE else None,
            "share combination": round(len(comb) / nE, 4) if nE else None,
            "rules": len(rulesE), "rules with a unit evaded by one modifier": len(rules_single),
            "rules with a unit needing a combination": len(rules_comb),
            "rules whose every unit needs a combination": len(rules_all_comb)}
        res["sufficient_set_size"] = dict(sorted(collections.Counter(
            len(Ssets[k]) for k in E).items()))
        res["sufficient_sets"] = {"+".join(s) if s else "(none)": n for s, n in
                                  collections.Counter(tuple(Ssets[k]) for k in E).most_common()}
        pm = {}
        for m in sorted({m for (_, m) in expected}):
            ds = [(k, lab) for (k, mm), (_, lab) in dec.items() if mm == m]
            ev = [k for k, _ in ds if k in Ssets and m in Ssets[k]]
            pm[m] = {"decisions": len(ds),
                     "outcomes": dict(collections.Counter(lab for _, lab in ds)),
                     "units where m applies": len({k for k, _ in ds}),
                     "rules where m applies": len({k[0] for k, _ in ds}),
                     "units evaded by m alone": len(ev),
                     "rules evaded by m alone": len({k[0] for k in ev}),
                     "full-EVADABLE units evaded by m alone": sum(1 for k in ev if k in set(E)),
                     "units where m is the only sufficient modifier":
                         sum(1 for k in units if Ssets[k] == [m])}
        res["per_modifier"] = pm
        U = [k for k in units if fclass(k) == "undecided"]
        newly = [k for k in U if Ssets[k]]
        res["undecided_resolved_by_monotonicity"] = {
            "undecided units": len(U), "newly decided EVADABLE": len(newly),
            "rules": len({k[0] for k in newly}),
            "by v3 verdict": dict(collections.Counter(full[k] for k in newly)),
            "sufficient modifiers": dict(collections.Counter(m for k in newly for m in Ssets[k]))}
        viol = [(k, m) for k in units if fclass(k) == "ROBUST" for m in Ssets[k]]
        res["monotonicity_check"] = {
            "full-ROBUST units": sum(1 for k in units if fclass(k) == "ROBUST"),
            "violations (EVADABLE under {m}, ROBUST under all)": len(viol),
            "verdict": "PASS" if not viol else "BLOCKER: monotonicity violated"}
        hit = [k for k in E if set(PREDICTION) & set(Ssets[k])]
        res["prediction_QuoteInsertion_or_RandomCase"] = {
            "full-EVADABLE units with either in S(u)": len(hit), "of": nE,
            "share": round(len(hit) / nE, 4) if nE else None,
            "modifier names present in the list": [m for m in PREDICTION
                                                   if any(mm == m for _, mm in expected)]}
        out[variant] = res
        if not conf and res["monotonicity_check"]["violations (EVADABLE under {m}, ROBUST under all)"]:
            problems.append("BLOCKER: monotonicity violated (see monotonicity_check)")
        if not conf and a.units_out:
            with open(a.units_out, "w", encoding="utf-8") as fh:
                for k in sorted(units):
                    fh.write(json.dumps({"key": list(k), "full": full.get(k), "class": cls[k],
                                         "sufficient": Ssets[k],
                                         "outcomes": {m: lab for m, (_, lab) in
                                                      sorted(units[k].items())}}) + "\n")
    out["problems"] = problems
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
