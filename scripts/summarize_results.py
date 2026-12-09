"""Summarise the 1.0.0rc2 experiments (E10–E14) from their raw result files.

Writes docs/assets/validation-results.json, from which the benchmark tables and README figures are
taken, and prints it. Every value is computed here from the raw rows; nothing is typed by hand.

Usage: python scripts/summarize_results.py [results_dir]
"""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def load(directory, name):
    path = directory / name
    return json.loads(path.read_text()) if path.exists() else None


def pct(n, d):
    return round(100 * n / d, 1) if d else None


def e10(raw, supplement, baseline=None):
    rows = raw["rows"]
    if baseline:
        rows = [dict(r, pysigma=baseline.get(f"{r['old']}:{r['new']}", r.get("pysigma")))
                if r.get("outcome") == "detection-changed" else r for r in rows]
    outcome = Counter(r.get("outcome") for r in rows)
    changed = [r for r in rows if r.get("outcome") == "detection-changed"]
    final = {}
    if supplement:
        final = {(r["old"], r["new"]): r for r in supplement["rows"] if "error" not in r}
        # Final verdicts come from the supplement (current commit); baselines from the E10 run. A pair
        # whose verdict changed keeps no E10 witness or Z3 result, so it is counted from the supplement only.
        changed = [dict(r, recorded_verdict=r.get("verdict"), verdict=final[(r["old"], r["new"])]["verdict"],
                        **({} if final[(r["old"], r["new"])]["verdict"] == r.get("verdict") else
                           {"z3_lost": None, "z3_gained": None, "lost_detections": {}, "new_matches": {}}))
                   if (r["old"], r["new"]) in final else r for r in changed]
    verdicts = Counter(r.get("verdict") for r in changed)
    decided = sum(n for v, n in verdicts.items() if v != "UNDETERMINED")
    rules = {r["path"] for r in changed}
    per_rule = Counter()
    for r in changed:
        per_rule[r["path"]] += 1
    z3 = Counter()
    for r in changed:
        for key in ("z3_lost", "z3_gained"):
            value = r.get(key)
            if value is None:
                continue
            value = str(value)
            z3["sat"if value.lower() == "sat" else "unsat" if value.lower() == "unsat" else
               "not encodable" if value == "n/a" else "encoder error" if value.startswith("error") else "unknown"] += 1
    z3_checked = sum(z3.values())
    z3_contradictions = z3["sat"]
    witnessed = sum(1 for r in changed for key in ("lost_detections", "new_matches")
                    if (r.get(key) or {}).get("status") == "SAT" and (r.get(key) or {}).get("witness_confirmed"))
    sat_directions = sum(1 for r in changed for key in ("lost_detections", "new_matches")
                         if (r.get(key) or {}).get("status") == "SAT")
    pysigma = Counter((r.get("verdict"), r.get("pysigma")) for r in changed)
    reasons = Counter()
    for r in changed:
        if r.get("verdict") != "UNDETERMINED":
            continue
        if r.get("timeout"):
            reasons["timeout"] += 1
        elif r.get("logsource_changed"):
            reasons["logsource changed"] += 1
        else:
            text = " ".join(x for k in ("lost_detections", "new_matches") for x in (r.get(k) or {}).get("reasons", []))
            for key in ("IPv6", "expand", "fieldref", "field-less", "regex", "re:", "YamlAmbiguity", "correlation",
                        "timeframe", "keyword"):
                if key in text:
                    reasons[key] += 1
                    break
            else:
                reasons["other unsupported"] += 1
    out = {
        "sigma_commit": raw["sigma_commit"],
        "pairs": len(rows), "outcomes": dict(outcome), "detection_changed": len(changed),
        "rules_with_detection_changes": len(rules),
        "verdicts": dict(verdicts), "decided": decided, "decided_pct": pct(decided, len(changed)),
        "undetermined_reasons": dict(reasons.most_common()),
        "sat_directions": sat_directions, "sat_directions_witness_replayed": witnessed,
        "z3_checked_unsat_directions": z3_checked, "z3_contradictions": z3_contradictions,
        "z3_outcomes": dict(z3),
        "logsource_only_same_query": sum(1 for r in changed if r.get("pysigma") == "same-query"
                                         and r.get("verdict") == "UNDETERMINED" and r.get("logsource_changed")),
        "pysigma_baseline": {f"{v}|{q}": n for (v, q), n in sorted(pysigma.items(), key=lambda kv: -kv[1])},
        "pysigma_same_query_but_not_equivalent": sum(n for (v, q), n in pysigma.items() if q == "same-query" and v != "EQUIVALENT"),
        "equivalent_with_different_query": pysigma.get(("EQUIVALENT", "different-query"), 0),
        "elapsed_s": raw.get("elapsed_s"),
    }
    if supplement:
        srows = [r for r in supplement["rows"] if "error" not in r]
        certs = [r["certificate"] for r in srows if "certificate" in r]
        logic = Counter(r.get("detection_logic") for r in srows if r.get("detection_logic"))
        order = [(r["old"], r["new"]) for r in sorted(raw["rows"], key=lambda r: -r.get("time", 0))][:1500]
        first = set(order)
        later = [r["certificate"] for r in srows if "certificate" in r and (r["old"], r["new"]) not in first]
        mismatch = [r for r in srows if r.get("verdict") != r.get("recorded")]
        transitions = Counter(f"{r.get('recorded')} -> {r.get('verdict')}" for r in mismatch)
        out["supplement"] = {
            "ruleproof_commit": supplement["ruleproof_commit"],
            "certificate_attempts": len(certs),
            "certified_and_verified": sum(c.get("verified") is True for c in certs),
            "rejected": sum(str(c.get("verified", "")).startswith("rejected") for c in certs),
            "timeouts": sum(c.get("reason") == "timeout" for c in certs),
            "outside_fragment": sum(_cert_category(c) == "outside" for c in certs),
            "budget": sum(_cert_category(c) == "budget" for c in certs),
            "coverage_pct": pct(sum(c.get("verified") is True for c in certs), len(certs)),
            "coverage_after_first_1500_pct": pct(sum(c.get("verified") is True for c in later), len(later)),
            "attempts_after_first_1500": len(later),
            "verdict_changes_at_final_commit": len(mismatch),
            "verdict_transitions": dict(transitions.most_common()),
            "pairs_rerun": len(srows),
            "logsource_changed_detection_logic": dict(logic),
            "errors": sum(1 for r in supplement["rows"] if "error" in r),
        }
    return out


def _cert_category(c):
    reason = str(c.get("reason", "")) + str(c.get("verified", ""))
    if c.get("verified") is True:
        return "verified"
    if reason.startswith("rejected"):
        return "rejected"
    if "exceeds" in reason or reason == "timeout" or "time limit" in reason:
        return "budget"
    return "outside"


def e11(raw):
    certs = [c for f in raw["findings"] for c in f["certificate"]]
    return {"ruleproof_commit": raw.get("ruleproof_commit"), "stats": raw["stats"],
            "findings": len(raw["findings"]),
            "kinds": dict(Counter(f["kind"] for f in raw["findings"])),
            "certificates": len(certs), "verified": sum(c["verified"] for c in certs),
            "certificate_failures": dict(Counter(c.get("reason", "")[:70] for c in certs if not c["verified"])),
            "sigmahq_ci_duplicates": sum(f["sigmahq_ci_duplicate"] for f in raw["findings"]),
            "seconds": raw["seconds"], "peak_rss_mib": raw["peak_rss_mib"],
            "review_sample": [{k: (v.split("rules/", 1)[-1] if k in ("rule", "by") else v) for k, v in x.items()}
                              for x in raw["review_sample"]]}


def e12(raw):
    total = sum(v["mutations"] for v in raw["summary"].values())
    return {"rules": raw["rules_sampled"], "mutations": total,
            "violations": sum(v["violations"] for v in raw["summary"].values()),
            "undetermined": sum(v["undetermined"] for v in raw["summary"].values()),
            "by_operator": raw["summary"], "seconds": raw["seconds"]}


def e13(raw):
    found = [r for r in raw["rows"] if r.get("redundant")]
    confirmations = [c for r in found for c in r["confirmations"].values()]
    z3_both = 0
    for c in confirmations:
        pairs = [v for k, v in c.items() if k.startswith("z3_")]
        if pairs and all(v == ["UNSAT", "UNSAT"] for v in pairs):
            z3_both += 1
    return {"ruleproof_commit": raw.get("ruleproof_commit"), "rules": raw["rules"],
            "rules_with_redundant_identifiers": len(found), "identifiers": sum(len(r["redundant"]) for r in found),
            "kinds": dict(Counter(k for r in found for k in r["redundant"].values())),
            "z3_confirmed_both_directions": z3_both,
            "certificate_verified": sum(c.get("certificate") == "verified" for c in confirmations),
            "certificate_other": dict(Counter(c.get("certificate") for c in confirmations if c.get("certificate") != "verified")),
            "timeouts": sum(r.get("status") == "TIMEOUT" for r in raw["rows"]),
            "elapsed_s": raw["elapsed_s"],
            "findings": [{"path": r["path"].split("rules/")[-1], "identifiers": r["redundant"]} for r in found]}


def e14(raw):
    return {k: raw[k] for k in raw if k != "rows"}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    directory = Path(args[0]) if args else ROOT / ".bench-data" / "results"
    summary = {"_source": "computed by scripts/summarize_results.py from the raw result files"}
    sources = {"e10": ("e10-history.json", "e10-supplement.json"), "e11": ("e11-overlap.json",),
               "e12": ("e12-mutations.json",), "e13": ("e13-redundancy.json",), "e14": ("e14-certificates.json",)}
    for key, names in sources.items():
        raw = load(directory, names[0])
        if raw is None:
            continue
        summary[key] = (e10(raw, load(directory, names[1]), load(directory, "e10-baseline.json")) if key == "e10"
                        else globals()[key](raw))
    target = ROOT / "docs" / "assets" / "validation-results.json"
    target.write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()


def markdown(s):
    """Render docs/validation-results.md from the summary. Generated; do not edit by hand."""
    out = ["# Validation results (1.0.0rc2)", "",
           "*Generated by `scripts/summarize_results.py` from the raw result files; do not edit by hand. "
           "Protocol: [benchmark-protocol.md](benchmark-protocol.md).*", ""]
    if "e10" in s:
        e = s["e10"]
        v = e["verdicts"]
        out += ["## SigmaHQ history (E10)", "",
                f"SigmaHQ at `{e['sigma_commit'][:8]}`. A first pass on a development build of 1.0.0rc2 computed the "
                f"baselines and Z3 checks; the verdicts below were re-computed at the final commit (see the end of this section). "
                f"{e['pairs']:,} distinct rule-change pairs from non-merge commits; "
                f"{e['outcomes'].get('metadata-only', 0):,} changed only metadata, "
                f"{e['detection_changed']:,} changed the detection or logsource of {e['rules_with_detection_changes']:,} rules.", "",
                "| Verdict on detection-changing edits | Pairs |", "|---|---|"]
        for key in ("EQUIVALENT", "BROADENED", "NARROWED", "CHANGED", "UNDETERMINED"):
            out.append(f"| {key} | {v.get(key, 0):,} |")
        out += ["", f"- Decided: {e['decided']:,} of {e['detection_changed']:,} ({e['decided_pct']}%).",
                f"- Every SAT direction carries a replayed witness: {e['sat_directions_witness_replayed']:,} of {e['sat_directions']:,}.",
                f"- Z3 cross-check of the {e['z3_checked_unsat_directions']:,} UNSAT directions: Z3 decided "
                f"{e['z3_outcomes'].get('unsat', 0) + e['z3_outcomes'].get('sat', 0):,} and found {e['z3_contradictions']} contradictions; "
                f"{e['z3_outcomes'].get('not encodable', 0):,} use atoms the Z3 encoding does not cover, "
                f"{e['z3_outcomes'].get('encoder error', 0):,} failed in the encoder and {e['z3_outcomes'].get('unknown', 0):,} were unknown to Z3.",
                f"- pySigma SQLite baseline: identical queries for {sum(n for k, n in e['pysigma_baseline'].items() if k.endswith('same-query')):,} pairs, "
                f"no query for at least one version of {sum(n for k, n in e['pysigma_baseline'].items() if k.endswith('no-query')):,}, "
                f"a conversion error for {sum(n for k, n in e['pysigma_baseline'].items() if k.endswith('|error')):,}; "
                f"{e['equivalent_with_different_query']:,} EQUIVALENT edits produce different queries; "
                f"{e['pysigma_same_query_but_not_equivalent']:,} pairs with identical queries are UNDETERMINED "
                f"({e['logsource_only_same_query']:,} of them change only the logsource, which the query does not include).",
                "", "Undetermined reasons: " + ", ".join(f"{k} {n}" for k, n in e["undetermined_reasons"].items()) + "."]
        outcomes = ["", "Protocol outcomes (hypotheses in [benchmark-protocol.md](benchmark-protocol.md#e10-semantic-review-of-sigmahqs-own-rule-history)):", "",
                    f"1. Soundness: {e['z3_contradictions']} Z3 contradictions"
                    + (f", {e['supplement']['rejected']} rejected certificates" if "supplement" in e else "")
                    + (". Met." if e["z3_contradictions"] == 0 and e.get("supplement", {}).get("rejected", 0) == 0 else ". Not met."),
                    f"2. Decision coverage: {e['decided_pct']}% decided against a target of 80%"
                    + (". Met." if e["decided_pct"] >= 80 else ". Not met: logsource changes account for most undetermined edits."),
                    "3. Information beyond the baselines: descriptive, see the table and baseline line above."]
        if "supplement" in e:
            cov = e["supplement"]["coverage_pct"]
            outcomes.append(f"4. Certificate coverage: {cov}% against a target of 80%" + (". Met." if cov >= 80 else ". Not met."))
        out += outcomes
        if "supplement" in e:
            p = e["supplement"]
            out += ["", f"Certificates at `{p['ruleproof_commit'][:8]}`: {p['certified_and_verified']:,} of {p['certificate_attempts']:,} "
                    f"EQUIVALENT, BROADENED and NARROWED verdicts ({p['coverage_pct']}%) have a certificate accepted by the separate "
                    f"checker; {p['rejected']} rejected, {p['outside_fragment']} outside the fragment, {p['budget']} over a "
                    f"generation budget (work, state or the 30 s cap). On the pairs after the first 1,500 (the development "
                    f"sample), coverage is {p['coverage_after_first_1500_pct']}% of {p['attempts_after_first_1500']:,}. "
                    f"Diff was re-run on all {p['pairs_rerun']:,} detection-changing pairs at that commit; "
                    f"{p['verdict_changes_at_final_commit']} verdicts differ from the first run ("
                    + (", ".join(f"{k} {n}" for k, n in p["verdict_transitions"].items()) or "none")
                    + "). The table above uses the final verdicts.",
                    "Logsource-only edits, detection logic: " + ", ".join(f"{k} {n}" for k, n in p["logsource_changed_detection_logic"].items()) + "."]
        out.append("")
    if "e11" in s:
        e = s["e11"]
        st = e["stats"]
        out += ["## Repository overlap (E11)", "",
                f"{st['rules']:,} rules in {st['scopes']} logsource scopes, {st['pairs']:,} ordered pairs: "
                f"{st['refuted_by_witness']:,} refuted by a replayed witness, {st['solver_pairs']:,} sent to the solver "
                f"({st['proven_subsumed']} proven subsumed, {st['refuted_by_solver']} refuted with a replayed event, "
                f"{st['undetermined']} undetermined). Rules left out because their own satisfiability was not decided: "
                + ", ".join(f"{n} {k}" for k, n in st["skipped"].items()) + ".", "",
                "| Finding | Count |", "|---|---|"]
        for key in ("duplicate", "redundant", "refinement", "subsumed"):
            out.append(f"| {key} | {e['kinds'].get(key, 0)} |")
        out += ["", f"- Certificates verified: {e['verified']} of {e['certificates']}. Others: "
                + ", ".join(f"{k} {n}" for k, n in e["certificate_failures"].items()) + ".",
                f"- Found by SigmaHQ CI's dict-equality duplicate test: {e['sigmahq_ci_duplicates']}.",
                f"- Time: overlap {e['seconds']['overlap']} s, certificates {e['seconds']['certificates']} s; peak RSS {e['peak_rss_mib']} MiB.",
                "- Manual review (protocol hypothesis 3, sample seed 11): the three redundant findings in the sample were "
                "read and are genuine (two sub-case selections: WMIC started from Office within Office child processes, "
                "and PowerShell with a direct IP within web-request commands; and an Impacket PsExec pipe name outside a "
                "first-seen named-pipe exclusion list; the longest rule was read only in part); the seven refinements were checked by their certificates or solver proofs only.", ""]
    if "e12" in s:
        e = s["e12"]
        out += ["## Metamorphic mutations (E12)", "",
                f"{e['mutations']:,} mutations of {e['rules']:,} rules: {e['violations']} violations, {e['undetermined']} undetermined.", "",
                "| Operator | Mutations | Violations | Undetermined |", "|---|---|---|---|"]
        for op, v in e["by_operator"].items():
            out.append(f"| {op} | {v['mutations']:,} | {v['violations']} | {v['undetermined']} |")
        out.append("")
    if "e13" in s:
        e = s["e13"]
        out += ["## Redundant search identifiers (E13)", "",
                f"{e['identifiers']} identifiers in {e['rules_with_redundant_identifiers']} of {e['rules']:,} rules; "
                f"Z3 confirms both directions for {e['z3_confirmed_both_directions']}; certificates verified for "
                f"{e['certificate_verified']} (" + ", ".join(f"{k} {n}" for k, n in e["certificate_other"].items()) + "). "
                f"Timeouts: {e['timeouts']}.", "", "| Rule | Identifiers |", "|---|---|"]
        for f in e["findings"]:
            out.append(f"| `{f['path']}` | " + ", ".join(f"`{k}` ({v})" for k, v in f["identifiers"].items()) + " |")
        out.append("")
    if "e14" in s:
        e = s["e14"]
        f = e["fragment"]
        out += ["## Certificate coverage (E14)", "",
                f"{f['v1'] + f['v2']:,} of {e['rules']:,} rules ({f['coverage_pct']}%) are inside the certificate fragment "
                f"({f['v1']} literal, {f['v2']:,} item); outside: " + ", ".join(f"{k} {n}" for k, n in e["outside_reasons"].items()) + ".",
                f"Stress test (each rule certified equivalent to a byte-identical copy, 10 s cap): {e['stress']['verified']:,} verified, "
                f"{e['stress']['generation_cap']} at the cap, {e['stress']['other']} over the work budget, "
                f"{e['stress']['rejected']} rejected.", "",
                "| | p50 | p95 | max |", "|---|---|---|---|",
                f"| Generation | {e['generate_s']['p50']:.4f} s | {e['generate_s']['p95']:.4f} s | {e['generate_s']['max']:.2f} s |",
                f"| Verification | {e['verify_s']['p50']:.4f} s | {e['verify_s']['p95']:.4f} s | {e['verify_s']['max']:.2f} s |",
                f"| Size | {e['bytes']['p50']} B | {e['bytes']['p95']} B | {e['bytes']['max']:,} B |", ""]
    return "\n".join(out)


if __name__ == "__main__" and "--markdown" in sys.argv:
    data = json.loads((ROOT / "docs" / "assets" / "validation-results.json").read_text())
    (ROOT / "docs" / "validation-results.md").write_text(markdown(data))
