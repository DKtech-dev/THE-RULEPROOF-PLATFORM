"""Fidelity of the regular obfuscation model against the public AMIDES evasions.

AMIDES (Uetz et al., USENIX Security 2024) released five SIEM-rule evasions (the rest are
withheld for ethical reasons). Each is a *same-goal* rewrite of a matched attack command: it
combines command-line obfuscation with benign content changes (a different file-name nonce,
payload, or equivalent flags) that do not affect the attacker's goal. A published evasion is
therefore not a pure surface transformation of its match command, so exact membership in a
regular closure is the wrong test.

This script decomposes each public evasion into its transformation components (annotated below
from the published match/evasion pair), classifies each component as inside RuleProof's regular
obfuscation model or as a richer equivalence outside it, and -- for the in-model mechanisms --
checks that RuleProof reproduces an evasion of a rule that keys on the affected token by applying
the same class to the match command.

The annotations are data derived by reading the public pairs; the classification and the
reproduction check are computed. Nothing here claims RuleProof reproduces the *entire* published
evasion; it reports exactly which mechanisms the regular model captures (2 of 5) and which it does
not (option aliasing, argument reordering, numeric value representation).
"""
from __future__ import annotations
import argparse, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))

from ruleproof import sigma, matcher, obfuscation as ob, robustness as rb

# Per-case decomposition of the five public AMIDES evasions. Each component names the
# transformation and whether RuleProof's regular model expresses it.
CASES = {
    "win_susp_schtask_creation": {
        "components": [
            ("quote insertion into /create (/\"create\")", "in_model", "quote_insertion"),
            ("image written with .exe (schtasks -> schtasks.exe)", "in_model", "exe_add"),
            ("payload change (/tr cmd.exe -> notepad.exe)", "benign_content", None),
        ],
        "keys_on": {"CommandLine|contains": " /create "},
        "mechanism_class": "quote_insertion",
        "token_in_match": "/create",
    },
    "win_mal_adwind": {
        "components": [
            ("executable-extension drop (cscript.exe -> cscript)", "in_model", "exe_drop"),
            ("file-name nonce change", "benign_content", None),
        ],
        # The extension-drop mechanism is in the regular model, but it evades only a rule that
        # reads the invoked image from the command-line token. A rule keyed on the Image field is
        # NOT evaded: the OS resolves `cscript` to `cscript.exe` and Sysmon logs the resolved
        # path, so Image always carries the extension. We therefore reproduce against a
        # command-line-token rule and record the Image-field caveat.
        "keys_on": {"CommandLine|startswith": "cscript.exe"},
        "mechanism_class": "exe_drop",
        "token_in_match": "cscript.exe",
        "note": "exe_drop evades only command-line-token rules; an Image-field rule is robust "
                "because Sysmon logs the OS-resolved image path (always ...\\cscript.exe).",
    },
    "win_susp_curl_download": {
        "components": [
            ("option alias (-O -> --remote-name)", "richer_equivalence", "option_alias"),
        ],
        "keys_on": {"CommandLine|contains": " -O "},
        "mechanism_class": None,
        "token_in_match": "-O",
    },
    "win_susp_procdump": {
        "components": [
            ("argument reordering with dummy token (-ma lsass -> ls -ma)", "richer_equivalence",
             "argument_reorder"),
        ],
        "keys_on": {"CommandLine|contains|all": ["-ma", "lsass"]},
        "mechanism_class": None,
        "token_in_match": "-ma lsass",
    },
    "win_vul_java_remote_debugging": {
        "components": [
            ("numeric value representation (127.0.0.1 -> 2130706433)", "richer_equivalence",
             "value_representation"),
            ("extra equivalent flags (server=y, suspend=n)", "richer_equivalence", "flag_padding"),
        ],
        "keys_on": {"CommandLine|contains": "address=127.0.0.1"},
        "mechanism_class": None,
        "token_in_match": "address=127.0.0.1",
    },
}


def reproduce(case, match_cmd):
    """For an in-model mechanism, build a minimal rule keyed on the affected token and check
    RuleProof proves it evadable from the match command via that class."""
    spec = CASES[case]
    keys = spec["keys_on"]
    doc = {"title": case, "logsource": {"category": "process_creation", "product": "windows"},
           "detection": {"sel": keys, "condition": "sel"}}
    rule = sigma.compile_rule(doc)
    if rule.error:
        return {"reproduced": None, "reason": f"minimal rule error: {rule.error}"}
    ev = {"CommandLine": match_cmd}
    if "Image" in next(iter(keys)) or any("Image" in k for k in keys):
        ev["Image"] = "C:\\Windows\\System32\\" + spec["token_in_match"]
    if matcher.evaluate(rule.doc, ev) is not True:
        return {"reproduced": None, "reason": "minimal rule does not match the match command"}
    cls = spec["mechanism_class"]
    if cls == "exe_drop" or cls == "exe_add":
        prof = ob.profile("exe", ["exe_drop"])
    elif cls:
        prof = ob.profile(cls, [cls])
    else:
        return {"reproduced": None, "reason": "no in-model mechanism"}
    res = rb.robustness(rule, ev, prof)
    return {"reproduced": res.verdict == "EVADABLE", "verdict": res.verdict,
            "witness": res.witness, "class": cls}


def load_matches(amides_root):
    import glob
    from ecs_to_sigma import map_event
    root = os.path.join(amides_root, "data/sigma/events/windows/process_creation")
    out = {}
    for p in sorted(glob.glob(os.path.join(root, "*", "*Match*.json"))):
        d = os.path.basename(os.path.dirname(p))
        if d not in out:
            try:
                out[d] = map_event(json.load(open(p, encoding="utf-8"))).get("CommandLine")
            except Exception:
                pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--amides", required=True)
    ap.add_argument("--models", default=None)
    ap.add_argument("--out", default=os.path.join(HERE, "data"))
    args = ap.parse_args()
    matches = load_matches(args.amides)

    report = {"cases": {}, "summary": {}}
    in_model = richer = 0
    reproduced = 0
    for case, spec in CASES.items():
        comps = spec["components"]
        cls_in = any(c[1] == "in_model" for c in comps)
        cls_rich = all(c[1] != "in_model" for c in comps if c[1] != "benign_content")
        in_model += cls_in
        richer += (not cls_in)
        rec = {"components": [{"transform": c[0], "class": c[1], "model": c[2]} for c in comps],
               "surface_mechanism_in_regular_model": cls_in}
        if spec.get("note"):
            rec["note"] = spec["note"]
        if spec["mechanism_class"] and case in matches and matches[case]:
            rep = reproduce(case, matches[case])
            rec["reproduction"] = rep
            if rep.get("reproduced"):
                reproduced += 1
        report["cases"][case] = rec

    report["summary"] = {
        "public_evasions": len(CASES),
        "surface_mechanism_in_regular_model": in_model,
        "requires_richer_equivalence_only": richer,
        "in_model_mechanisms_reproduced_by_ruleproof": reproduced,
        "out_of_model_classes": sorted({c[2] for s in CASES.values() for c in s["components"]
                                        if c[1] == "richer_equivalence"}),
    }
    os.makedirs(args.out, exist_ok=True)
    json.dump(report, open(os.path.join(args.out, "amides_fidelity.json"), "w"), indent=1)
    print(json.dumps(report["summary"], indent=2))
    for case, rec in report["cases"].items():
        rep = rec.get("reproduction", {})
        print(f"  {case:32s} in_model={rec['surface_mechanism_in_regular_model']} "
              f"reproduced={rep.get('reproduced')}")


if __name__ == "__main__":
    main()
