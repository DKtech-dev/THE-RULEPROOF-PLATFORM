#!/usr/bin/env python3
"""Re-decision of v3 verdicts under model v4 (E12 amendment A2, consequence; registry "V4-R").

Patches applied before any decision, in this process and its forked workers:
- argfuscator_global.GlobalModel  -> model_v4.GlobalModelV4 (respacing stage; inputs restricted
  to D4 in the forward chain);
- ToolProfile.check_domain        -> v3's check plus the D4 check;
- ToolProfile.closure / closure_sound / generates -> model_v4.closure4 / generates4 (the exact
  per-command semantics with respacing, used by the concrete search and by the confirmation
  of counterexamples);
- universal.local_included       -> always False. The v3 local over-approximation is not
  validated against the renderer's spacing, so its shortcut is disabled (only slower; the
  exact chain decides).

Two modes:
  robust   every ROBUST (rule, tool, profile, domain) unit of the v3 records is re-decided under
           scope (ii) with E10's driver (exp_first_token.main, unchanged): STILL_ROBUST /
           FLIPPED_EVADABLE / UNDETERMINED / TIMEOUT / ERROR.
  witness  every EVADABLE unit's recorded witness is replayed: generates4(original, witness).
           That the rule matches the original and misses the witness was confirmed in E0 and
           does not depend on the generator model. Outcomes: CONFIRMED, NOT_GENERATED,
           OUT_OF_D4, ERROR. Units that are not CONFIRMED need a re-decision
           (registered separately); they are not counted as robust.

  python exp_redecide_v4.py robust  --records R --rules DIR --models DIR --out DIR [--timeout 240]
  python exp_redecide_v4.py witness --records R --rules DIR --models DIR --out DIR
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
INF = os.path.join(HERE, "..")
sys.path.insert(0, HERE)
sys.path.insert(0, INF)
sys.path.insert(0, os.path.join(INF, "..", "..", "src"))
sys.path.insert(0, os.path.join(INF, "..", "robustness"))

import model_v4 as m4  # noqa: E402
from ruleproof import argfuscator as af  # noqa: E402
from ruleproof import argfuscator_global as ag  # noqa: E402
from ruleproof import universal as uv  # noqa: E402

_check = af.ToolProfile.check_domain


def _check_domain4(self, command, tokens=None):
    if not m4.in_domain4(command):
        raise af.OutOfDomain("v4: the command contains a character with a multi-character upper case")
    return _check(self, command, tokens)


def apply_patches():
    af.ToolProfile.check_domain = _check_domain4
    af.ToolProfile.closure_sound = lambda self, c, *a, **k: m4.closure4(self, c)
    af.ToolProfile.closure = lambda self, c, *a, **k: m4.closure4(self, c)[0]
    af.ToolProfile.generates = lambda self, c, x: m4.generates4(self, c, x)
    ag.GlobalModel = m4.GlobalModelV4
    uv.local_included = lambda profile, L, M: False


def witness_mode(a):
    import exp_certify as xc
    xc.load(a.rules, a.models)
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, "witness_v4_records.jsonl")
    n = 0
    with open(path, "w", encoding="utf-8") as fh:
        for line in open(a.records, encoding="utf-8"):
            r = json.loads(line)
            for p in r.get("profiles", []):
                for dom in ("trimmed", "all"):
                    d = p.get(dom) or {}
                    if d.get("verdict") != "EVADABLE":
                        continue
                    rec = {"key": [r["rule"], r["title"], r["tool"], int(p["profile"]), dom]}
                    t0 = time.time()
                    try:
                        prof = xc._profile(r["tool"], int(p["profile"]))
                        c, x = d["original"], d["witness"]
                        if not m4.in_domain4(c):
                            rec["outcome"] = "OUT_OF_D4"
                        elif not m4.generates4(prof, c, x):
                            rec["outcome"] = "NOT_GENERATED"
                        else:
                            rec["outcome"] = "CONFIRMED"
                    except Exception as e:                  # noqa: BLE001  reported, not dropped
                        rec["outcome"] = "ERROR"
                        rec["error"] = f"{type(e).__name__}: {e}"[:300]
                    rec["seconds"] = round(time.time() - t0, 2)
                    fh.write(json.dumps(rec) + "\n")
                    n += 1
    print(f"{n} EVADABLE units replayed -> {path}")


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("robust", "witness"):
        sys.exit(__doc__)
    mode, argv = sys.argv[1], sys.argv[2:]
    apply_patches()
    if mode == "robust":
        import exp_first_token as ft
        ft.main(argv)
    else:
        import argparse
        ap = argparse.ArgumentParser()
        for k in ("--records", "--rules", "--models", "--out"):
            ap.add_argument(k, required=True)
        witness_mode(ap.parse_args(argv))


if __name__ == "__main__":
    main()
