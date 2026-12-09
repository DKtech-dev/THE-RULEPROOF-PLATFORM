"""Integrity audit: are the witnesses of the superseded model generator outputs?

``exp_robustness_sound.py`` (superseded) reported 229 EVADABLE (rule, AMIDES command) pairs with a
witness obfuscation, under an obfuscation model that over-approximated ArgFuscator. This audit
re-checks every such witness against the *exact* per-command closure of ArgFuscator's generator
(:mod:`ruleproof.argfuscator`), under each Windows profile of the command's executable:

* ``generated``: some profile's exact closure contains the witness (the old evasion stands);
* ``not_generated``: every profile's closure is computable and none contains it (an artefact
  of the old model's over-approximation);
* ``outside_domain``: the exact model abstains on the command (OutOfDomain) for every profile;
* ``no_model``: no Windows profile for the executable.

Usage:
    python audit_old_witnesses.py --pairs data/sound_attack_pairs.json \
        --models $EXT/argfuscator/models --out data/old_witness_audit.json

Only the summary is written to ``--out`` (and committed); the per-pair records, which contain
AMIDES command lines, go to ``<out>.records.json`` and are not redistributed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))

from ruleproof import argfuscator as af  # noqa: E402


def classify(rec, models):
    exe = rec["exe"]
    tool = exe[:-4] if exe.endswith(".exe") else exe
    profiles = models.get(tool) or models.get(exe)
    if not profiles:
        return "no_model", None
    ood = 0
    for p in profiles:
        try:
            if p.closure(rec["CommandLine"]).accepts(rec["witness"]):
                return "generated", p.index
        except af.OutOfDomain:
            ood += 1
    return ("outside_domain" if ood == len(profiles) else "not_generated"), None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    models = af.load_models(a.models)
    recs = [r for r in json.load(open(a.pairs, encoding="utf-8")) if r.get("verdict") == "EVADABLE"]
    out, counts, by_class = [], Counter(), Counter()
    rules = {}
    for r in recs:
        k, idx = classify(r, models)
        counts[k] += 1
        rules.setdefault(r["rule"], set()).add(k)
        if k == "not_generated":
            for c in r.get("classes", []):
                by_class[c] += 1
        out.append({"rule": r["rule"], "exe": r["exe"], "command": r["CommandLine"],
                    "witness": r["witness"], "audit": k, "profile": idx})
    s = {"old_evadable_pairs": len(recs), "audit": dict(counts),
         "rules_with_a_generated_witness": sum("generated" in v for v in rules.values()),
         "rules_only_not_generated": sum(v == {"not_generated"} for v in rules.values()),
         "not_generated_by_declared_classes": dict(by_class)}
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump({"summary": s}, fh, indent=1, ensure_ascii=False)
    with open(a.out[:-5] + ".records.json" if a.out.endswith(".json") else a.out + ".records",
              "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, ensure_ascii=False)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
