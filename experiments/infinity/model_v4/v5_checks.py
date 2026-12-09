#!/usr/bin/env python3
"""V5 checks 3 and 4 (registry V5).

  profiles  Check 3. For every loaded profile: is it shifty (v5 adds the SedShift stage), and
            if not, are v5's stages exactly v4's (same names, same order, no SedShift)? For a
            non-shifty profile closure5 returns closure4 by construction. Prints the shifty
            profiles and any non-shifty profile whose stages differ.
  redecide  Check 4. Every trimmed unit (rule, tool, profile) on a shifty profile is decided
            under v5, scope (ii) (tool=None), D4. The patches are those of exp_redecide_v4,
            with v5 in place of v4 (local shortcut disabled). One JSON line per unit.

  python v5_checks.py profiles --models DIR
  python v5_checks.py redecide --models DIR --rules DIR [--timeout 900] [--out FILE]
"""
import argparse, json, os, signal, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
INF = os.path.join(HERE, "..")
for p in (HERE, INF, os.path.join(INF, "..", "..", "src"), os.path.join(INF, "..", "robustness")):
    sys.path.insert(0, p)
import model_v4 as m4  # noqa: E402
import model_v5 as m5  # noqa: E402
from ruleproof import argfuscator as af, argfuscator_global as ag, universal as uv  # noqa: E402


def profiles(a):
    models = af.load_models(a.models)
    n = bad = 0
    for tool in sorted(models):
        for q in models[tool]:
            if not q.modelled():
                continue
            n += 1
            s4 = [nm for nm, _ in m4.GlobalModelV4(q, None).stages]
            s5 = [nm for nm, _ in m5.GlobalModelV5(q, None).stages]
            if m5.shifty(q):
                print(json.dumps({"tool": tool, "profile": q.index, "shifty": True, "v4": s4, "v5": s5}))
            elif s4 != s5:
                bad += 1
                print(json.dumps({"tool": tool, "profile": q.index, "shifty": False, "DIFFERS": True, "v4": s4, "v5": s5}))
    print(f"profiles with a modelled modifier: {n}; non-shifty profiles whose stages differ: {bad}")


class _TO(BaseException):
    pass


def redecide(a):
    import exp_universal as eu
    from exp_redecide_v4 import _check_domain4
    af.ToolProfile.check_domain = _check_domain4
    af.ToolProfile.closure_sound = lambda self, c, *x, **k: m5.closure5(self, c)
    af.ToolProfile.closure = lambda self, c, *x, **k: m5.closure5(self, c)[0]
    af.ToolProfile.generates = lambda self, c, x: m5.generates5(self, c, x)
    ag.GlobalModel = m5.GlobalModelV5
    uv.local_included = lambda profile, L, M: False
    af.set_enabled("all")
    eu._load(a.models, a.rules, None)
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(_TO()))
    out = open(a.out, "w", encoding="utf-8") if a.out else sys.stdout
    for path, title, tool, _ in eu.tasks(a.models, a.rules):
        for q in eu.G["models"][tool]:
            if not m5.shifty(q):
                continue
            rule = next(r for r in eu.G["rules"][path] if (r.title or "") == (title or ""))
            rec = {"key": [os.path.basename(path), title or "", tool, int(q.index), "trimmed"], "scope": "ii"}
            t0 = time.time()
            signal.alarm(a.timeout)
            try:
                r = uv.universal_robustness(rule, q, None, domain="trimmed")
                rec.update(verdict=r.verdict, reason=r.reason)
                if r.verdict == uv.EVADABLE:
                    rec.update(original=r.original, witness=r.witness,
                               v4_generates=bool(m4.generates4(q, r.original, r.witness)) if m4.in_domain4(r.original) else None)
            except _TO:
                rec.update(verdict="TIMEOUT")
            except Exception as e:  # noqa: BLE001
                rec.update(verdict="ERROR", reason=f"{type(e).__name__}: {e}"[:300])
            finally:
                signal.alarm(0)
            rec["seconds"] = round(time.time() - t0, 2)
            out.write(json.dumps(rec, ensure_ascii=False) + "\n"); out.flush()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("profiles", "redecide"))
    ap.add_argument("--models", required=True)
    ap.add_argument("--rules")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--out")
    a = ap.parse_args()
    (profiles if a.mode == "profiles" else redecide)(a)


if __name__ == "__main__":
    main()
