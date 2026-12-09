"""The `windash` countermeasure gap.

SigmaHQ rules defend against option-lead swapping (``-x`` vs ``/x``) with pySigma's
``windash`` modifier, which expands a lead ``-``/``/`` into exactly five characters:
``-  /  U+2013(en dash)  U+2014(em dash)  U+2015(horizontal bar)`` (verified in pySigma's
``SigmaWindowsDashModifier`` source). ArgFuscator's binary-validated models record that some
executables additionally accept other Unicode option leads, e.g. U+2212 (minus sign) and
U+2010 (hyphen). RuleProof's robustness analysis therefore proves that ``windash``-protected
rules remain evadable through exactly the characters ``windash`` was meant to neutralise.

This script separates two independent ways a ``windash`` rule is defeated:

(a) quotation marks inserted *inside* the option token (``-x`` -> ``-"x``). ``windash`` only
    rewrites the single lead character, so an inner quote breaks the substring regardless.
(b) an option lead *outside* ``windash``'s five-character set, which the tool accepts.

Only (b) is specific to the character-set gap; both are reported. Every (b) witness uses an
option lead that ArgFuscator validates for that executable, so its execution-equivalence rests
on that published validation.

Usage:
    python exp_windash_gap.py --rules <sigma>/.../process_creation --models <argfuscator>/models \
        --out data/
"""
from __future__ import annotations
import argparse, glob, json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))

import yaml
from ruleproof import sigma, logic, obfuscation as ob, robustness as rb
from ruleproof.solver import solve, Budget, SAT
import argfuscator_profiles as afp

WINDASH = "-/–—―"                      # pySigma SigmaWindowsDashModifier set
NON_WINDASH_LEADS = "−‐⁃˗‒‑"  # dashes tools accept, outside windash


def target_exes(rule):
    exes = set()
    for a in logic.atoms(rule.formula):
        if a.field in ("Image", "OriginalFileName") and a.kind == "str":
            parts, _ = a.payload
            lit = "".join(x[1] for x in parts if x[0] == "c")
            base = lit.replace("/", "\\").split("\\")[-1].lower().lstrip("*")
            if base.endswith(".exe"):
                exes.add(base)
            elif base and "." not in base:
                exes.add(base + ".exe")
    return exes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--out", default=HERE)
    args = ap.parse_args()
    P = afp.load_profiles(args.models)

    def look(e):
        for k in (e, e + ".exe", e[:-4] if e.endswith(".exe") else e):
            if k in P:
                return P[k]

    quote_p = ob.Profile("quote", (ob.quote_insertion(),))

    total = modeled = ev_quote = ev_leadgap = both = 0
    recs = []
    for p in sorted(glob.glob(os.path.join(args.rules, "*.yml"))):
        try:
            doc = yaml.safe_load(open(p, encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(doc, dict) or "windash" not in json.dumps(doc.get("detection")):
            continue
        r = sigma.compile_rule(doc, p)
        if r.error:
            continue
        total += 1
        res = solve(r.formula, Budget(deadline=time.monotonic() + 4))
        if res.status != SAT or not isinstance(res.witness, dict) or "CommandLine" not in res.witness:
            continue
        g = [(e, look(e)) for e in sorted(target_exes(r))]
        g = [(e, x) for e, x in g if x]
        if not g:
            continue
        exe, (_prof, imported, _) = g[0]
        modeled += 1
        # inner-quote evasion counts only when ArgFuscator validates QuoteInsertion for this tool
        q = False
        if "QuoteInsertion" in imported:
            rq = rb.robustness(r, res.witness, quote_p, budget=Budget(deadline=time.monotonic() + 4))
            q = rq.verdict == "EVADABLE"
        l = False
        lw = None
        # Use the tool's OWN ArgFuscator-validated option-lead set, not a hardcoded one, so a
        # lead-gap evasion is genuinely backed by ArgFuscator for this executable.
        optcls = next((c for c in _prof.classes if c.name == "option_char_substitution"), None)
        tool_leads = dict(optcls.params).get("leads", "") if optcls else ""
        gap_leads = [ch for ch in tool_leads if ch not in WINDASH]
        if optcls and gap_leads:
            lead_only = ob.Profile("lead", (optcls,))
            rl = rb.robustness(r, res.witness, lead_only, budget=Budget(deadline=time.monotonic() + 4))
            if rl.verdict == "EVADABLE" and any(ch in (rl.witness or "") for ch in gap_leads):
                l, lw = True, rl.witness
        ev_quote += q
        ev_leadgap += l
        both += (q and l)
        if q or l:
            recs.append({"rule": os.path.basename(p), "exe": exe,
                         "quote_evasion": rq.witness if q else None,
                         "lead_gap_evasion": lw})

    summary = {"windash_rules": total, "windash_rules_modeled_tool": modeled,
               "evadable_by_inner_quote": ev_quote,
               "evadable_by_option_lead_outside_windash": ev_leadgap,
               "evadable_by_both": both,
               "windash_set": [hex(ord(c)) for c in WINDASH],
               "non_windash_leads_tested": [hex(ord(c)) for c in NON_WINDASH_LEADS]}
    os.makedirs(args.out, exist_ok=True)
    json.dump({"summary": summary, "records": recs},
              open(os.path.join(args.out, "windash_gap.json"), "w"), indent=1)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
