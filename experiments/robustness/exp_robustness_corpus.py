"""Obfuscation-robustness of SigmaHQ process-creation rules.

For every rule in a SigmaHQ ``process_creation`` checkout this experiment decides, for each
declared obfuscation profile, whether the rule can be evaded by command-line obfuscation
(:mod:`ruleproof.robustness`). Each rule is seeded with a concrete event it matches:

* ``witness`` seed -- a satisfying event found by RuleProof's own solver (corpus coverage);
* ``attack`` seed -- a real malicious process command line from the AMIDES artifact
  (Uetz et al., USENIX Security 2024) that the rule matches (operationally grounded).

Output: a per-rule JSONL record and a summary JSON. Nothing here depends on network access at
run time; paths to the SigmaHQ checkout and the extracted AMIDES attacks are arguments.

Usage:
    python exp_robustness_corpus.py --rules <sigma>/rules/windows/process_creation \
        --attacks data/amides_matches.json --out data/
"""
from __future__ import annotations
import argparse, json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))

import yaml
from ruleproof import sigma, matcher, obfuscation as ob, robustness as rb
from ruleproof.solver import solve, Budget, SAT

# Obfuscation profiles, grouped by the strength of the execution-equivalence they assume.
PROFILES = {
    # Tier 1: the inserted/added characters remain in the invoked program's own command line and
    # the program parses its arguments identically. Strongest, simplest equivalence.
    "char_insertion": ["char_insertion"],
    "quote_insertion": ["quote_insertion"],
    # Tier 2: the tool treats option-lead characters / image extension / letter case as equivalent.
    "option_char_substitution": ["option_char_substitution"],
    "exe_drop": ["exe_drop"],
    "random_case": ["random_case"],
    # Combined argument-surface model (tier 1 + option-char substitution).
    "arg_surface": ["char_insertion", "quote_insertion", "option_char_substitution"],
}


def compiled_rules(root):
    for dirpath, _, names in os.walk(root):
        for name in sorted(names):
            if not name.endswith((".yml", ".yaml")):
                continue
            path = os.path.join(dirpath, name)
            try:
                docs = list(yaml.safe_load_all(open(path, encoding="utf-8")))
            except Exception as e:
                yield path, None, f"yaml: {e}"
                continue
            try:
                docs = sigma.expand_collection([d for d in docs if isinstance(d, dict)])
            except Exception as e:
                yield path, None, f"collection: {e}"
                continue
            for doc in docs:
                if isinstance(doc, dict) and doc.get("detection"):
                    yield path, sigma.compile_rule(doc, path), None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", required=True)
    ap.add_argument("--attacks", default=None)
    ap.add_argument("--out", default=HERE)
    ap.add_argument("--budget-ms", type=int, default=4000)
    ap.add_argument("--max-states", type=int, default=50_000)
    args = ap.parse_args()

    attacks = []
    if args.attacks and os.path.exists(args.attacks):
        attacks = [r["event"] for r in json.load(open(args.attacks)) if r["event"].get("CommandLine")]

    profiles = {name: ob.profile(name, cls) for name, cls in PROFILES.items()}
    recs = []
    t0 = time.time()
    n = 0
    for path, rule, err in compiled_rules(args.rules):
        n += 1
        rec = {"path": os.path.relpath(path, args.rules), "title": getattr(rule, "title", ""),
               "id": getattr(rule, "rid", "")}
        if rule is None or rule.error:
            rec["seed"] = None
            rec["error"] = err or rule.error
            recs.append(rec)
            continue
        budget = Budget(deadline=time.monotonic() + args.budget_ms / 1000.0)
        res = solve(rule.formula, budget)
        if res.status != SAT or not isinstance(res.witness, dict):
            rec["seed"] = None
            rec["error"] = f"no satisfying seed ({res.status})"
            recs.append(rec)
            continue
        seed = res.witness
        rec["seed"] = seed
        rec["has_commandline_atom"] = any(
            a.field == rb.DEFAULT_TARGET for a in _atoms(rule))
        rec["profiles"] = {}
        for pname, prof in profiles.items():
            b = Budget(deadline=time.monotonic() + args.budget_ms / 1000.0)
            r = rb.robustness(rule, seed, prof, budget=b, max_states=args.max_states)
            rec["profiles"][pname] = {"verdict": r.verdict, "witness": r.witness,
                                      "dropped": r.dropped, "reason": r.reason,
                                      "terms": r.terms_checked}
        # real-attack-seeded (arg_surface profile) on any attack this rule matches
        hits = []
        for ev in attacks:
            try:
                if matcher.evaluate(rule.doc, ev) is True:
                    b = Budget(deadline=time.monotonic() + args.budget_ms / 1000.0)
                    r = rb.robustness(rule, ev, profiles["arg_surface"], budget=b,
                                      max_states=args.max_states)
                    hits.append({"CommandLine": ev.get("CommandLine"), "verdict": r.verdict,
                                 "witness": r.witness, "dropped": r.dropped, "reason": r.reason})
            except Exception as e:
                hits.append({"CommandLine": ev.get("CommandLine"), "verdict": "ERROR", "reason": str(e)})
        if hits:
            rec["attack_seeded"] = hits
        recs.append(rec)
        if n % 100 == 0:
            print(f"  {n} rules, {time.time()-t0:.0f}s", file=sys.stderr)

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "robustness_corpus.jsonl"), "w") as fh:
        for r in recs:
            fh.write(json.dumps(r, default=str) + "\n")
    summary = summarize(recs)
    summary["elapsed_s"] = round(time.time() - t0, 1)
    summary["rules_seen"] = n
    json.dump(summary, open(os.path.join(args.out, "robustness_summary.json"), "w"), indent=2)
    print(json.dumps(summary, indent=2))


def _atoms(rule):
    from ruleproof import logic
    return logic.atoms(rule.formula)


def summarize(recs):
    seeded = [r for r in recs if r.get("seed") is not None]
    out = {"rules_total": len(recs), "rules_seeded": len(seeded),
           "rules_unseeded": len(recs) - len(seeded), "by_profile": {}}
    for pname in PROFILES:
        counts = {"EVADABLE": 0, "ROBUST": 0, "UNDETERMINED": 0}
        for r in seeded:
            v = r["profiles"][pname]["verdict"]
            counts[v] = counts.get(v, 0) + 1
        out["by_profile"][pname] = counts
    atk = [h for r in recs for h in r.get("attack_seeded", [])]
    out["attack_seeded"] = {
        "pairs": len(atk),
        "rules_with_attack": sum(1 for r in recs if r.get("attack_seeded")),
        "EVADABLE": sum(1 for h in atk if h["verdict"] == "EVADABLE"),
        "ROBUST": sum(1 for h in atk if h["verdict"] == "ROBUST"),
        "UNDETERMINED": sum(1 for h in atk if h["verdict"] == "UNDETERMINED"),
    }
    return out


if __name__ == "__main__":
    main()
