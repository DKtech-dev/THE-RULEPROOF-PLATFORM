#!/usr/bin/env python3
"""Certificates under model v4, attacker scope (ii) (limitation L31; registry V4-C).

Runs exp_certify_scope2.py (and thereby exp_certify.py's robust mode) unchanged, except:
- the certified chain is v4's: after the BMP restriction a D4 restriction (no character with a
  multi-character upper case), and a respacing stage before Erase (model_v4.respace_sft);
- the exact re-check of counterexamples and every per-command decision use v4's semantics
  (exp_redecide_v4.apply_patches: closure4 / generates4 / D4 domain check; GlobalModelV4).
The patches are applied in this process before any worker forks. The frozen code is not edited.

  python exp_certify_v4.py --records R --rules DIR --models DIR --out DIR [--domain trimmed]
      [--chars] [--timeout 900] [--order small] [--limit N]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import exp_redecide_v4 as rd  # noqa: E402
import model_v4 as m4  # noqa: E402

rd.apply_patches()

import exp_certify_scope2 as s2  # noqa: E402  (patches certify.stage_sfts to scope (ii))
import certify  # noqa: E402
from ruleproof import sfa  # noqa: E402

_scope2 = certify.stage_sfts


def stage_sfts_v4(profile, tool, domain):
    st = _scope2(profile, tool, domain)                # scope (ii): tool is replaced by None there
    G = m4.GlobalModelV4.of(profile, None)
    out = []
    for name, obj in st:
        if name == "Erase":
            out.append(("Respace", ("sft", G.respace)))
        out.append((name, obj))
        if name == "BMP":
            out.append(("D4", ("restrict", sfa.any_string(m4.DOMAIN4_CHARS))))
    names = [n for n, _ in out]
    assert names.index("D4") == names.index("BMP") + 1 and names.index("Respace") == names.index("Erase") - 1
    return out


certify.stage_sfts = stage_sfts_v4

if __name__ == "__main__":
    argv = sys.argv[1:]
    if "--mode" not in argv:
        argv = ["--mode", "robust"] + argv
    s2.xc.main(argv)
