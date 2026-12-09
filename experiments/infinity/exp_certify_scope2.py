"""E1-ii: certificates for attacker scope (ii), an arbitrary first token (finding R6-1, E10).

Runs exp_certify.py's robust mode unchanged, except that the τ⁺ chain is built with
`GlobalModel.of(profile, None)`: the first-token restriction `type_ok(profile, tool)` is lifted to
`type_ok(profile, None)`. The tool still selects the profile, and every other stage is identical.
The patch is applied in this process before any worker forks (exp_certify uses the fork
context), so the frozen OMEGA code and exp_certify.py are not edited.

Planned units: every (rule, tool, profile, domain) that v3 E0 found ROBUST under scope (i). The
units that E10 found FLIPPED_EVADABLE are included on purpose. For them the procedure should
produce a counterexample. exp_certify labels a counterexample confirmed by the exact recheck as
"UNSOUND?". Under this scope that is the expected confirmation of an E10 flip, not a soundness
alarm, so the record is re-labelled EVADABLE_CONFIRMED and keeps the original label in
`verdict_raw`.

  python exp_certify_scope2.py --records <v3 universal_records.jsonl> --rules DIR --models DIR \
      --out DIR [--domain trimmed] [--chars] [--timeout 900] [--order small]
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import certify  # noqa: E402
import exp_certify as xc  # noqa: E402

_stage_sfts = certify.stage_sfts
_exact_recheck = xc.exact_recheck
_task_robust = xc.task_robust


def stage_sfts_scope2(profile, tool, domain):
    return _stage_sfts(profile, None, domain)


def exact_recheck_scope2(rule, profile, tool, domain, phi, ev, P, cex):
    return _exact_recheck(rule, profile, None, domain, phi, ev, P, cex)


def task_robust_scope2(key, tool, pidx, domain, timeout):
    out = _task_robust(key, tool, pidx, domain, timeout)
    out["scope"] = "ii (first token unrestricted)"
    if out.get("verdict") == "UNSOUND?":
        out["verdict_raw"] = out["verdict"]
        out["verdict"] = "EVADABLE_CONFIRMED"
    return out


certify.stage_sfts = stage_sfts_scope2
xc.exact_recheck = exact_recheck_scope2
xc.task_robust = task_robust_scope2

if __name__ == "__main__":
    argv = sys.argv[1:]
    if "--mode" not in argv:
        argv = ["--mode", "robust"] + argv
    if argv[argv.index("--mode") + 1] != "robust":
        sys.exit("scope (ii) wrapper: only --mode robust")
    xc.main(argv)
