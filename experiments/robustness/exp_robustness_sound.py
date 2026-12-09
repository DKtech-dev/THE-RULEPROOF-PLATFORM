"""Sound, ArgFuscator-gated obfuscation-robustness of SigmaHQ process-creation rules.

Every evasion reported here is produced under the obfuscation classes that ArgFuscator has
*validated against the real binary* for the command's executable, so the execution-equivalence
of the witness rests on that published validation rather than on an unverified assumption that
all tools behave alike. The decision procedure (RuleProof's product-automata emptiness) is exact;
the equivalence is the only external assumption and it is the one ArgFuscator supplies.

Two layers:

A. attack-seeded -- real malicious command lines from AMIDES (USENIX Security 2024). For each
   attack whose executable has an ArgFuscator model, every SigmaHQ rule the attack matches is
   tested under that executable's validated classes.
B. target-seeded -- corpus coverage. For each rule that depends on the command line and that
   names a target executable (via Image/OriginalFileName) with an ArgFuscator model, the rule is
   tested under that executable's validated classes, seeded with a satisfying event.

Usage:
    python exp_robustness_sound.py --rules <sigma>/.../process_creation \
        --attacks data/amides_matches.json --models <argfuscator>/models --out data/
"""
from __future__ import annotations
import argparse, json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))

import yaml
from ruleproof import sigma, matcher, logic, robustness as rb
from ruleproof.solver import solve, Budget, SAT
import argfuscator_profiles as afp
from exp_robustness_corpus import compiled_rules


def lookup(profiles, exe):
    if not exe:
        return None
    for key in (exe, exe + ".exe", exe[:-4] if exe.endswith(".exe") else exe):
        if key in profiles:
            return profiles[key]
    return None


def rule_target_exes(rule):
    """Basenames named by the rule's Image / OriginalFileName string atoms."""
    exes = set()
    for a in logic.atoms(rule.formula):
        if a.field in ("Image", "OriginalFileName") and a.kind == "str":
            parts, _ = a.payload
            lit = "".join(p[1] for p in parts if p[0] == "c")
            base = lit.replace("/", "\\").split("\\")[-1].lower().lstrip("*")
            if base.endswith(".exe"):
                exes.add(base)
            elif base and "." not in base:
                exes.add(base + ".exe")
    return exes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", required=True)
    ap.add_argument("--attacks", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--out", default=HERE)
    ap.add_argument("--budget-ms", type=int, default=4000)
    args = ap.parse_args()

    profiles = afp.load_profiles(args.models)
    attacks = [r["event"] for r in json.load(open(args.attacks)) if r["event"].get("CommandLine")]
    for ev in attacks:
        ev["_exe"] = afp.executable_of(ev["CommandLine"])

    rules = [(path, r) for path, r, err in compiled_rules(args.rules) if r is not None and not r.error]
    print(f"{len(rules)} rules, {len(attacks)} attacks, {len(profiles)} tool models", file=sys.stderr)

    attack_pairs = []
    target_recs = []
    t0 = time.time()
    for i, (path, rule) in enumerate(rules):
        rel = os.path.relpath(path, args.rules)
        # ---- layer A: real attacks this rule matches, gated by the attack's executable ----
        for ev in attacks:
            try:
                if matcher.evaluate(rule.doc, ev) is not True:
                    continue
            except Exception:
                continue
            prof = lookup(profiles, ev["_exe"])
            if prof is None:
                attack_pairs.append({"rule": rel, "exe": ev["_exe"], "verdict": "NO_MODEL",
                                     "CommandLine": ev["CommandLine"]})
                continue
            p, imported, _ = prof
            b = Budget(deadline=time.monotonic() + args.budget_ms / 1000.0)
            res = rb.robustness(rule, {k: v for k, v in ev.items() if not k.startswith("_")}, p, budget=b)
            attack_pairs.append({"rule": rel, "exe": ev["_exe"], "classes": imported,
                                 "verdict": res.verdict, "CommandLine": ev["CommandLine"],
                                 "witness": res.witness, "dropped": res.dropped, "reason": res.reason})
        # ---- layer B: corpus coverage, gated by the rule's named target executable ----
        b = Budget(deadline=time.monotonic() + args.budget_ms / 1000.0)
        res = solve(rule.formula, b)
        if res.status != SAT or not isinstance(res.witness, dict):
            continue
        seed = res.witness
        if rb.DEFAULT_TARGET not in seed:
            continue  # rule does not depend on the command line
        exes = rule_target_exes(rule)
        gated = [(e, lookup(profiles, e)) for e in sorted(exes)]
        gated = [(e, g) for e, g in gated if g is not None]
        if not gated:
            target_recs.append({"rule": rel, "title": rule.title, "exe": None, "verdict": "NO_MODEL"})
            continue
        exe, (p, imported, _) = gated[0]
        b = Budget(deadline=time.monotonic() + args.budget_ms / 1000.0)
        res2 = rb.robustness(rule, seed, p, budget=b)
        target_recs.append({"rule": rel, "title": rule.title, "exe": exe, "classes": imported,
                            "verdict": res2.verdict, "seed_cl": seed.get("CommandLine"),
                            "witness": res2.witness, "dropped": res2.dropped, "reason": res2.reason})
        if (i + 1) % 200 == 0:
            print(f"  {i+1}/{len(rules)} rules, {time.time()-t0:.0f}s", file=sys.stderr)

    os.makedirs(args.out, exist_ok=True)
    json.dump(attack_pairs, open(os.path.join(args.out, "sound_attack_pairs.json"), "w"), indent=1)
    json.dump(target_recs, open(os.path.join(args.out, "sound_target_recs.json"), "w"), indent=1)

    def tally(items, keyset=None):
        c = {}
        for it in items:
            c[it["verdict"]] = c.get(it["verdict"], 0) + 1
        return c

    modeled_pairs = [p for p in attack_pairs if p["verdict"] != "NO_MODEL"]
    modeled_targets = [t for t in target_recs if t["verdict"] != "NO_MODEL"]
    summary = {
        "elapsed_s": round(time.time() - t0, 1),
        "argfuscator_models": len(profiles),
        "layer_A_attack_seeded": {
            "pairs_total": len(attack_pairs),
            "pairs_with_model": len(modeled_pairs),
            "verdicts": tally(modeled_pairs),
            "unique_rules_evadable": len({p["rule"] for p in modeled_pairs if p["verdict"] == "EVADABLE"}),
            "unique_attacks_evadable": len({p["CommandLine"] for p in modeled_pairs if p["verdict"] == "EVADABLE"}),
        },
        "layer_B_target_seeded": {
            "rules_cmdline_dependent_named_tool": len(modeled_targets),
            "verdicts": tally(modeled_targets),
            "no_model": sum(1 for t in target_recs if t["verdict"] == "NO_MODEL"),
        },
    }
    json.dump(summary, open(os.path.join(args.out, "sound_summary.json"), "w"), indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
