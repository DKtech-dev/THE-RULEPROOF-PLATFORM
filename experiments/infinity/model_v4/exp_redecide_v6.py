#!/usr/bin/env python3
"""F-ORD item 3: decide units under model v6 (the profile-file order, the UI's default).

Patches, before any model is built: model_v6.enable() (ToolProfile.ordered = profile-file
order); GlobalModel = v5's (SHIFT on shifty profiles); closure / closure_sound / generates = v5's
exact per-command semantics (an over-approximation on shifty profiles); check_domain = v3's check
plus D4' (V5 amendment A2); universal.local_included disabled (as in V4-R). Frozen code is
called, not modified.

Input: a JSON-lines unit list, each line [rule_file, title, tool, profile, domain]. Output: one
record per unit: verdict, reason, seconds, and for EVADABLE the original, the witness and
whether the witness is SHIFTY (on a shifty profile, where v6's semantics over-approximates and
the witness needs another confirmation).

  python exp_redecide_v6.py --units FILE --rules DIR --models DIR --out FILE \
      [--scope i|ii] [--timeout 900] [--part K/M] [--mem-gib 3]
"""
import argparse, json, os, resource, signal, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
INF = os.path.join(HERE, "..")
for p in (HERE, INF, os.path.join(INF, "..", "..", "src"), os.path.join(INF, "..", "robustness")):
    sys.path.insert(0, p)
import model_v6 as m6  # noqa: E402
m6.enable()
import model_v5 as m5  # noqa: E402
from ruleproof import argfuscator as af, argfuscator_global as ag, universal as uv  # noqa: E402

_check = af.ToolProfile.check_domain


def _check_domain5(self, command, tokens=None):
    if not m5.in_domain5(command):
        raise af.OutOfDomain("v5: outside D4'")
    return _check(self, command, tokens)


def apply_patches():
    af.ToolProfile.check_domain = _check_domain5
    af.ToolProfile.closure_sound = lambda self, c, *a, **k: m5.closure5(self, c)
    af.ToolProfile.closure = lambda self, c, *a, **k: m5.closure5(self, c)[0]
    af.ToolProfile.generates = lambda self, c, x: m5.generates5(self, c, x)
    ag.GlobalModel = m5.GlobalModelV5
    uv.local_included = lambda profile, L, M: False


class _TO(BaseException):
    pass


def main():
    ap = argparse.ArgumentParser()
    for k in ("--units", "--rules", "--models", "--out"):
        ap.add_argument(k, required=True)
    ap.add_argument("--scope", choices=("i", "ii"), default="i")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--part", default="0/1")
    ap.add_argument("--mem-gib", type=float, default=3.0)
    a = ap.parse_args()
    if a.mem_gib:
        lim = int(a.mem_gib * 2**30)
        resource.setrlimit(resource.RLIMIT_AS, (lim, lim))
    K, M = map(int, a.part.split("/"))
    apply_patches()
    import exp_universal as eu
    af.set_enabled("all")
    eu._load(a.models, a.rules, None)
    byname = {(os.path.basename(p), r.title or ""): r for p, rs in eu.G["rules"].items() for r in rs}
    units = [json.loads(l) for l in open(a.units, encoding="utf-8") if l.strip()]
    units.sort(key=json.dumps)
    mine = [u for j, u in enumerate(units) if j % M == K]
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(_TO()))
    with open(a.out, "w", encoding="utf-8") as fh:
        for u in mine:
            rule_file, title, tool, pidx, dom = u
            rec = {"key": u, "scope": a.scope, "model": "v6"}
            t0 = time.time()
            signal.alarm(a.timeout)
            try:
                rule = byname[(rule_file, title)]
                prof = next(q for q in eu.G["models"][tool] if q.index == int(pidx))
                r = uv.universal_robustness(rule, prof, tool if a.scope == "i" else None, domain=dom)
                rec.update(verdict=r.verdict, reason=r.reason)
                if r.verdict == uv.EVADABLE:
                    rec.update(original=r.original, witness=r.witness, shifty=m5.shifty(prof))
            except _TO:
                rec.update(verdict="TIMEOUT")
            except MemoryError:
                rec.update(verdict="ERROR", reason="MemoryError")
            except Exception as e:  # noqa: BLE001
                rec.update(verdict="ERROR", reason=f"{type(e).__name__}: {e}"[:300])
            finally:
                signal.alarm(0)
            rec["seconds"] = round(time.time() - t0, 2)
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n"); fh.flush()
    print("done", flush=True)


if __name__ == "__main__":
    main()
