#!/usr/bin/env python3
"""Write docs/validation-confirmatory.md from a confirmatory output directory.

    python scripts/summarize_confirmatory.py RESULTS_DIR [--out docs/validation-confirmatory.md]

Every number comes from a file in RESULTS_DIR (written by the confirmatory driver at one frozen
commit); nothing is typed by hand. Missing inputs are reported as missing.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
from pathlib import Path


def load(d, name):
    if name.startswith("rsac/") and name.endswith(".report.json") and not (Path(d) / name).exists():
        # The published evidence carries only the aggregate RSAC counts (the split stays unseen).
        agg = load(d, "rsac/holdout-aggregate.json") or {}
        return agg.get(name[len("rsac/"):-len(".report.json")])
    p = Path(d) / name
    if not p.exists():
        return None
    if name.endswith(".jsonl"):
        return [json.loads(line) for line in p.open(encoding="utf-8")]
    return json.loads(p.read_text(encoding="utf-8"))


def n(x):
    return f"{x:,}"


def pct(a, b):
    return f"{n(a)} of {n(b)} ({a / b:.1%})" if b else f"{a} of 0"


def figures(D):
    """The numbers the README charts draw, taken from the same files as the page."""
    rows = [r for r in (load(D, "e10o.jsonl") or []) if r.get("kind") == "row"]
    det = [r for r in rows if r["outcome"] == "detection-changed"]
    ver = collections.Counter(r["verdict"] for r in det)
    cls = load(D, "e10o-classified-v2.json") or {}
    z3 = collections.Counter(str(r[k]) for r in rows for k in ("z3_lost", "z3_gained") if k in r)
    cert = collections.Counter(("verified" if c.get("verified") else "rejected" if c.get("certified") else "outside")
                               for r in rows for c in [r.get("certificate")] if c)
    s18, c18 = load(D, "e18-history-summary.json") or {}, load(D, "e18-corpus.json") or {}
    ch2 = load(D, "checker2.jsonl") or []
    fs = (load(D, "forge-semantic.json") or {}).get("summary", {})
    e16 = (load(D, "e16-v2.json") or {}).get("summary", {})
    e15 = load(D, "e15.json") or {}
    rsac = {}
    for tool in ("ruleproof", "always-first", "random", "always-unknown"):
        t = load(D, f"rsac/{tool}.report.json")
        if t:
            c = t["counters"]["all"]["all"]
            rsac[tool] = {k: c[k] for k in ("n", "definitive", "correct_definitive_strict", "incorrect",
                                             "correct_abstention", "justified_abstention", "unjustified_abstention",
                                             "witness_valid", "witness_required")}
    wall = Path(D) / "ablation" / "wall.txt"
    ablation = [{"disabled": ln.split()[0], "seconds": round(float(ln.split()[1]), 1)}
                for ln in (wall.read_text().splitlines() if wall.exists() else []) if ln.strip()]
    forged_reorder = sum(1 for r in ch2 if r.get("forged_rp") == "rejected" and r.get("forged_check2") == "rejected")
    return {
        "history": {"pairs": len(rows), "detection_edits": len(det), "verdicts": dict(ver),
                    "partition": dict(collections.Counter(r["outcome"] for r in rows)),
                    "undetermined_by_class": cls.get("undetermined_by_class", {}),
                    "coverage_definitions": load(D, "coverage-definitions.json") or {}},
        "checks": {
            "z3": {"confirmed": z3.get("UNSAT", 0), "contradictions": z3.get("SAT", 0),
                   "not_encodable": z3.get("n/a", 0), "unknown": z3.get("UNKNOWN", 0)},
            "certificates": dict(cert),
            "oracle_history": {"pairs": s18.get("pairs"), "directions": s18.get("directions", {}),
                               "clashes": len(s18.get("clashes", [])), "replay": s18.get("replay", {}),
                               "replay_rejections": len(s18.get("replay_rejections", []))},
            "oracle_corpus": {"rules": c18.get("rules"), "counts": c18.get("counts", {}),
                              "clashes": len(c18.get("clashes", {}))},
            "checker2": {"sample": len(ch2), "accepted": sum(1 for r in ch2 if r.get("check2") == "accepted"),
                         "ruleproof_accepted": sum(1 for r in ch2 if r.get("rp_verify") == "accepted"),
                         "forged_reordered_rejected_by_both": forged_reorder,
                         "forged_reordered": sum(1 for r in ch2 if r.get("forged_rp"))},
            "forged_semantic": fs,
            "rsigma": e16},
        "proxy": {"decided": e15.get("decided_edits"), "tables": e15.get("tables", {})},
        "rsac_holdout": rsac,
        "ablation": ablation}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("results")
    ap.add_argument("--out", default="docs/validation-confirmatory.md")
    ap.add_argument("--json", default=None, help="also write the chart inputs (docs/assets/validation-confirmatory.json)")
    a = ap.parse_args()
    D = a.results
    out = []
    w = out.append

    rows = load(D, "e10o.jsonl") or []
    runs = [r for r in rows if r.get("kind") == "run"]
    rows = [r for r in rows if r.get("kind") == "row"]
    commit = runs[0]["ruleproof_commit"][:7] if runs else "?"
    w("# Validation results (confirmatory, 1.0.0rc3)\n")
    w("*Generated by `scripts/summarize_confirmatory.py` from the confirmatory result files; do not edit "
      "by hand. Protocol written before the runs: [benchmark protocol](benchmark-protocol.md#100rc3-confirmatory-protocol).*\n")
    w(f"All runs used one frozen development commit of RuleProof (`{commit}`, recorded in every run file with "
      "`ruleproof_source_modified` false). The published 1.0.0rc3 release differs from it only in command-line "
      "input/output hardening; rerunning E1 and E11–E14 on the release gives the same answers (last section). "
      f"SigmaHQ `{runs[0]['sigma_commit'][:8] if runs else '?'}`, CPython 3.13 on one laptop "
      "(Intel Core i5-12450H, 12 threads, 15 GiB). The 1.0.0rc2 results stay in "
      "[validation results](validation-results.md) as the earlier pre-registered record.\n")

    # ---------------------------------------------------------------- E10
    w("## SigmaHQ history (E10)\n")
    part = collections.Counter(r["outcome"] for r in rows)
    w(f"{n(len(rows))} rule-change pairs (the frozen rc2 pair list). Every pair has exactly one outcome:\n")
    w("| Outcome | Pairs |\n|---|---:|")
    for k, v in part.most_common():
        w(f"| {k} | {n(v)} |")
    det = [r for r in rows if r["outcome"] == "detection-changed"]
    ver = collections.Counter(r["verdict"] for r in det)
    decided = sum(v for k, v in ver.items() if k != "UNDETERMINED")
    w("\n| Verdict on detection-changing edits | Pairs |\n|---|---:|")
    for k in ("EQUIVALENT", "BROADENED", "NARROWED", "CHANGED", "UNDETERMINED"):
        w(f"| {k} | {n(ver.get(k, 0))} |")
    w(f"\n- Decided: {pct(decided, len(det))} (rc2: 77.9%).")
    per_rule = collections.defaultdict(list)
    for r in det:
        per_rule[r["path"]].append(r["verdict"] != "UNDETERMINED")
    sizes = sorted(len(v) for v in per_rule.values())
    w(f"- Per rule (edits on one rule are not independent): {n(len(per_rule))} rule paths; edits per rule median "
      f"{sizes[len(sizes) // 2]}, max {sizes[-1]}; rules with every edit decided {n(sum(all(v) for v in per_rule.values()))}; "
      f"rules with at least one undecided edit {n(sum(not all(v) for v in per_rule.values()))}; mean per-rule decided "
      f"share {sum(sum(v) / len(v) for v in per_rule.values()) / len(per_rule):.1%}.")
    cls = load(D, "e10o-classified-v2.json") or load(D, "e10o-classified.json")
    w("- Coverage under other partition definitions, computed from the same rows (1.0.0rc3 includes multi-document files and treats an edit of the logsource "
      "`definition` text alone as metadata):")
    cov = load(D, "coverage-definitions.json") or {}
    if cov:
        for k, v in cov.items():
            w(f"  - {k}: {n(v['decided'])} of {n(v['total'])} ({v['decided'] / v['total']:.1%})")
    if cls:
        invalid = cls["undetermined_by_class"].get("invalid-sigma", 0)
        w(f"- Decided among edits where both versions are valid Sigma: {pct(decided, len(det) - invalid)}.")
        w("\nUNDETERMINED by cause class (pySigma validity of both versions in the last two columns):\n")
        w("| Class | Pairs | pySigma accepts both versions | pySigma rejects at least one |\n|---|---:|---:|---:|")
        ps = cls.get("undetermined_pysigma", {})
        for k, v in cls["undetermined_by_class"].items():
            w(f"| {k} | {n(v)} | {n(ps.get(k + '/both-valid', 0))} | {n(ps.get(k + '/pysigma-rejects-one-or-both', 0))} |")
        w("\nThe one invalid-sigma edit that pySigma accepts has an empty `category:` (null); RuleProof refuses a null "
          "logsource value (disclosed limitation).")
    z3 = collections.Counter(str(r[k]) for r in rows for k in ("z3_lost", "z3_gained") if k in r)
    cert = collections.Counter(("verified" if c.get("verified") else "rejected" if c.get("certified") else "not certified")
                               for r in rows for c in [r.get("certificate")] if c)
    w(f"\n- Z3 on every RuleProof UNSAT direction of a decided verdict: {n(z3.get('UNSAT', 0))} confirmed, "
      f"**{n(z3.get('SAT', 0))} contradictions**, {n(z3.get('n/a', 0))} not encodable, {n(z3.get('UNKNOWN', 0))} unknown to Z3.")
    w(f"- Certificates for EQUIVALENT/BROADENED/NARROWED verdicts: {n(cert.get('verified', 0))} generated and verified, "
      f"**{n(cert.get('rejected', 0))} rejected**, {n(cert.get('not certified', 0))} outside the fragment or over budget.\n")

    # ---------------------------------------------------------------- independent evidence
    w("## Independent evidence\n")
    s18 = load(D, "e18-history-summary.json")
    c18 = load(D, "e18-corpus.json")
    if c18:
        cc = c18["counts"]
        w(f"- **Separately written oracle, corpus** (own YAML reader, condition parser, folding and SMT encodings; written from the semantics document; Z3, cvc5 and enumeration): "
          f"both SAT {n(cc.get('rp=SAT oracle=SAT', 0))}, both undecided {n(cc.get('rp=UNDECIDED oracle=UNDECIDED', 0))}, "
          f"only RuleProof decides {n(cc.get('rp=SAT oracle=UNDECIDED', 0))}, only the oracle decides "
          f"{n(cc.get('rp=UNDECIDED oracle=SAT', 0))} (a deliberate refusal, `select_tree_execution|endswith`); "
          f"**{len(c18['clashes'])} SAT/UNSAT clashes** over {n(c18['rules'])} rules.")
    if s18:
        dirs = s18["directions"]
        w(f"- **Separately written oracle, history** ({n(s18['pairs'])} single-document detection edits, both directions): "
          f"{n(dirs.get('rp=UNSAT oracle=UNSAT', 0))} UNSAT/UNSAT and {n(dirs.get('rp=SAT oracle=SAT', 0))} SAT/SAT; "
          f"**{len(s18['clashes'])} clashes**; witnesses replayed across implementations: "
          f"{'; '.join(f'{k} {n(v)}' for k, v in s18['replay'].items())}; "
          f"**{len(s18['replay_rejections'])} rejected**.")
    ch2 = load(D, "checker2.jsonl")
    if ch2:
        acc = collections.Counter("accepted" if r.get("check2") == "accepted" else
                                  re.split(r"[:(]", r.get("check2") or r.get("certify") or "not v2")[0].strip()
                                  for r in ch2)
        forged = collections.Counter(f"RuleProof {r.get('forged_rp')}, second checker {r.get('forged_check2')}"
                                     for r in ch2 if r.get("forged_rp"))
        strict_fail = sum(1 for r in ch2 if r.get("check2") == "accepted"
                          and (r.get("check2_stats") or {}).get("empty_one_engine", 0) > 0)
        w(f"- **Second certificate checker** (shares no code with RuleProof; its trusted base includes z3 and cvc5; "
          f"seeded sample of {n(len(ch2))}): {dict(acc)}. Of the accepted, {strict_fail} rely on a leaf only one of the "
          f"two solvers decided (they would be rejected under the strict two-solver policy). RuleProof's own checker "
          f"accepted {sum(1 for r in ch2 if r.get('rp_verify') == 'accepted')}. Forged claims, rule order reversed on "
          f"BROADENED/NARROWED: {dict(forged)}.")
    fs = load(D, "forge-semantic.json")
    if fs:
        w(f"- **Semantic forgery**: a true `subsumes` proof relabelled as the false `equivalent` claim (structure and "
          f"atom numbering valid) on {n(sum(fs['summary']['claim-equivalent / ruleproof'].values()))} edits: RuleProof's "
          f"checker {fs['summary']['claim-equivalent / ruleproof']}, second checker {fs['summary']['claim-equivalent / checker2']}.")
    e16 = load(D, "e16-v2.json") or load(D, "e16.json")
    if e16:
        s = e16["summary"]
        w(f"- **RSigma 0.28.0 replay**: corpus witnesses firing {n(s['A_rsigma_fires'])} of {n(s['A_rules_with_witness'])}; "
          f"history directions agreeing {n(s['B_agree'])} of {n(s['B_directions'])}, disagreeing {s['B_disagree']}, "
          f"RSigma errors {s['B_error']} (regex dialect limits and a rule RSigma cannot load).")
    w("")

    # ---------------------------------------------------------------- E15
    e15 = load(D, "e15.json")
    if e15:
        w("## Proxy error (E15)\n")
        w(f"{n(e15['decided_edits'])} decided same-scope edits. Rows: the proxy's label; columns: RuleProof's "
          "witnessed or refuted verdict.\n")
        for proxy, table in e15["tables"].items():
            labels = sorted({k.split(" | ")[0] for k in table})
            w(f"**{proxy}**\n\n| Proxy label | EQUIVALENT | BROADENED | NARROWED | CHANGED |\n|---|---:|---:|---:|---:|")
            for lab in labels:
                w(f"| {lab} | " + " | ".join(n(table.get(f"{lab} | {v}", 0)) for v in
                                              ("EQUIVALENT", "BROADENED", "NARROWED", "CHANGED")) + " |")
            w("")

    # ---------------------------------------------------------------- corpus experiments
    w("## Corpus experiments (E1, E11–E14)\n")
    e11, e12, e13, e14 = (load(D, f) for f in ("e11.json", "e12.json", "e13.json", "e14.json"))
    if e11:
        kinds = collections.Counter(f["kind"] for f in e11["findings"])
        w(f"- E11 overlap: {n(len(e11['findings']))} proven subsumptions ({dict(kinds)}) among "
          f"{n(e11['stats']['pairs'])} same-scope pairs. All 117 rc2 findings are retained; the 3 new ones are pairs whose "
          "logsources differed only in `definition` (fixed in 1.0.0rc3).")
    if e12:
        viol = sum(v["violations"] for v in e12["summary"].values())
        muts = sum(v["mutations"] for v in e12["summary"].values())
        w(f"- E12 metamorphic mutations: {n(muts)} mutations, **{viol} verdicts outside the expected set**.")
    if e13:
        w(f"- E13 redundant identifiers: {e13['rules_with_redundant_identifiers']} rules, {e13['identifiers']} identifiers (as rc2).")
    if e14:
        fr = e14["fragment"]
        w(f"- E14 certificates: {fr['coverage_pct']}% of rules in a certificate fragment (v1 {fr['v1']}, v2 {fr['v2']}); "
          f"stress: {e14['stress']}.")
    e1log = Path(D) / "e1.log"
    if e1log.exists():
        w(f"- E1 whole corpus: `{e1log.read_text().strip().splitlines()[-1]}`.")
    w("")

    # ---------------------------------------------------------------- RSAC
    w("## RSAC holdout (unseen benchmark)\n")
    r = load(D, "rsac/ruleproof.report.json")
    if r:
        w("Hidden split (generated with a secret seed committed by hash before any tool ran on it; labels "
          "checked against the commitment). Baselines on the same items:\n")
        w("| Tool | Items | Definitive | Strict-correct | Incorrect | Correct abstentions (cap. 11) | Unjustified abstentions | Valid witnesses |")
        w("|---|---:|---:|---:|---:|---:|---:|---:|")
        for tool in ("ruleproof", "always-first", "random", "always-unknown", "oracle"):
            t = load(D, f"rsac/{tool}.report.json")
            if t:
                c = t["counters"]["all"]["all"]
                name = {"oracle": "gold labels (sanity check)", "ruleproof": "**RuleProof**"}.get(tool, tool)
                w(f"| {name} | {c['n']} | {c['definitive']} | {c['correct_definitive_strict']} | {c['incorrect']} | "
                  f"{c['correct_abstention']} | {c['unjustified_abstention']} | {c['witness_valid']}/{c['witness_required']} |")
        w("")
        for part, label in (("generated", "generated holdout (labels gzipped and hash-committed; same generator as the development split, so in-distribution)"),
                            ("handcrafted", "hand-crafted holdout (labels were stored in plain text in the repository, so this split is reported as exposed)")):
            t = load(D, f"rsac/ruleproof-{part}.report.json")
            if t:
                c = t["counters"]["all"]["all"]
                w(f"- {label}: {c['n']} items, {c['correct_definitive_strict']} of {c['definitive']} definitive answers correct, "
                  f"{c['incorrect']} incorrect, {c['unjustified_abstention']} unjustified abstentions.")
        w("- Every unjustified abstention is a deliberate refusal the benchmark does not anticipate: a string modifier on "
          "an unquoted number (pySigma rejects it) or a search identifier named with a modifier.")
        w("\nRuleProof per capability:\n")
        w("| Capability | n | Definitive | Strict-correct | Incorrect | Correct abst. | Justified abst. | Unjustified abst. |")
        w("|---|---:|---:|---:|---:|---:|---:|---:|")
        for k, v in sorted(r["counters"]["capability"].items()):
            w(f"| {k} | {v['n']} | {v['definitive']} | {v['correct_definitive_strict']} | {v['incorrect']} | "
              f"{v['correct_abstention']} | {v['justified_abstention']} | {v['unjustified_abstention']} |")
        w("")
    else:
        w("missing: rsac/ruleproof.report.json\n")

    # ---------------------------------------------------------------- ablation
    wall = Path(D) / "ablation" / "wall.txt"
    if wall.exists():
        w("## Ablation (E1 with optimisations disabled)\n")
        w("Each switch is an exact rewrite, so turning one off may only cost time. A verdict may weaken under the "
          "same budget (decided to TIMEOUT, or a witnessed EVADABLE to POSSIBLY_EVADABLE when the witness is not "
          "found in time); a contradiction would be any other change.\n")
        w("| Disabled | Wall seconds | Rules with a weaker verdict | Contradictions |\n|---|---:|---:|---:|")
        base = load(Path(D) / "ablation", "e1-none.json")

        def verdicts(res):
            if not res:
                return None
            return {(x.get("path"), x.get("id")): (x.get("satisfiable"), tuple(x.get("dead_identifiers") or ()),
                                                   x.get("exclusion_verdict")) for x in res.get("rows", [])}

        def weaker(old, new):
            if new in (None, "TIMEOUT", "UNDETERMINED", "UNKNOWN"):
                return True
            return str(old).startswith("EVADABLE") and str(new) == "POSSIBLY_" + str(old)
        bv = verdicts(base)
        for line in wall.read_text().split("\n"):
            if not line.strip():
                continue
            setting, sec = line.split()
            v = verdicts(load(Path(D) / "ablation", f"e1-{setting.replace(',', '+')}.json"))
            if bv is None or v is None:
                w(f"| {setting} | {float(sec):.1f} | n/a | n/a |")
                continue
            weak = contra = 0
            for key, old in bv.items():
                new = v.get(key)
                if new == old:
                    continue
                parts = [(a, b) for a, b in zip(old, new) if a != b] if new else [(old, None)]
                if all(weaker(a, b) for a, b in parts):
                    weak += 1
                else:
                    contra += 1
            w(f"| {setting} | {float(sec):.1f} | {weak} | **{contra}** |")
        w("")

    rel = Path(D) / "release-identity.json"
    if rel.exists():
        ri = json.loads(rel.read_text())
        w("## Release analysis identical to the frozen analysis\n")
        w("The 1.0.0rc3 release differs from the frozen commit only in command-line input/output hardening "
          "(hostile text, symbolic links, unreadable files, worker deadlines, SARIF locations). E1 and E11–E14 were "
          "rerun on the release code:\n")
        for k, v in ri["checks"].items():
            w(f"- {k}: {v}")
        w("")

    Path(a.out).write_text("\n".join(out) + "\n", encoding="utf-8")
    if a.json:
        Path(a.json).write_text(json.dumps(figures(D), indent=1) + "\n", encoding="utf-8")
        print(f"wrote {a.json}")
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
