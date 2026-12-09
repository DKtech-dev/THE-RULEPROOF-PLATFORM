"""Are the obfuscation components of the public AMIDES evasions in ArgFuscator's generator support?

Research extension; supersedes nothing in the submitted manuscript.

``amides_fidelity.py`` classified the components of the five public AMIDES evasions (Uetz et
al., USENIX Security 2024) against the earlier, class-based model. This script asks the sharper
question for the exact model of ArgFuscator's generator (all ten modifiers): for each component
that is a surface rewrite, apply *only* that rewrite to the published match command and decide
exactly (``ToolProfile.generates``) whether some Windows profile of the executable can produce
the result. A component is in the support iff some profile generates it; a positive answer is
also replayed by the independent re-implementation.

Only verdicts are written (no AMIDES command lines: the data is not redistributed).

Usage:
    python amides_fidelity_exact.py --amides $EXT/amides --models $EXT/argfuscator/models \
        --out data/amides_fidelity_exact.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))

from ruleproof import argfuscator as af  # noqa: E402
from amides_fidelity import load_matches  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "af_replay", os.path.join(ROOT, "independent", "argfuscator-replay", "replay.py"))
replay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(replay)

# (case, executable, component, old, new): the component's surface rewrite as a replacement of
# the first occurrence of ``old`` in the match command (annotations of amides_fidelity.py).
COMPONENTS = [
    ("win_susp_schtask_creation", "schtasks", "quote insertion (/create -> /\"create\")",
     "/create", '/"create"'),
    ("win_susp_schtask_creation", "schtasks", "executable written with .exe",
     "schtasks ", "schtasks.exe "),
    ("win_mal_adwind", "cscript", "executable-extension drop (cscript.exe -> cscript)",
     "cscript.exe", "cscript"),
    ("win_susp_curl_download", "curl", "option alias (-O -> --remote-name)",
     " -O ", " --remote-name "),
    ("win_susp_procdump", "procdump", "argument reordering (-ma lsass -> lsass -ma)",
     "-ma lsass", "lsass -ma"),
    ("win_vul_java_remote_debugging", "java", "numeric address (127.0.0.1 -> 2130706433)",
     "127.0.0.1", "2130706433"),
]


def decide(models, tool, c, x):
    """(verdict, profile, replay) for x as an output of the tool's profiles on c."""
    profiles = models.get(tool)
    if not profiles:
        return "NO_MODEL", None, None
    seen_domain = False
    for p in profiles:
        try:
            if p.generates(c, x):
                trace = p.explain(c, x)
                doc = {"command": c, "witness": x, "trace": trace, "model": p.replay_model()}
                ok, why = replay.check(doc) if trace is not None else (False, "no trace")
                return "IN_SUPPORT", p.index, "CONFIRMED" if ok else f"REFUTED: {why}"
            seen_domain = True
        except af.OutOfDomain:
            continue
    return ("NOT_IN_SUPPORT" if seen_domain else "OUT_OF_DOMAIN"), None, None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--amides", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    models = af.load_models(a.models)
    matches = load_matches(a.amides)
    out = []
    for case, tool, comp, old, new in COMPONENTS:
        c = matches.get(case)
        rec = {"case": case, "tool": tool, "component": comp}
        if not c:
            rec["verdict"] = "NO_MATCH_COMMAND"
        elif old not in c:
            # case-insensitive fallback: the annotation's token as the command spells it
            i = c.lower().find(old.lower())
            if i < 0:
                rec["verdict"] = "TOKEN_NOT_IN_MATCH"
                out.append(rec)
                continue
            old = c[i:i + len(old)]
        if c and "verdict" not in rec:
            x = c.replace(old, new, 1)
            rec["verdict"], rec["profile"], rec["replay"] = decide(models, tool, c, x)
        out.append(rec)
    s = {"components": len(out),
         "in_support": sum(r["verdict"] == "IN_SUPPORT" for r in out),
         "cases_with_a_component_in_support": len({r["case"] for r in out if r["verdict"] == "IN_SUPPORT"}),
         "cases": len({r["case"] for r in out}),
         "records": out}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(s, fh, indent=2)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
