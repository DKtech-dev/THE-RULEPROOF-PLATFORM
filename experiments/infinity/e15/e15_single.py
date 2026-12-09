#!/usr/bin/env python3
"""E15 (registry): minimal-mechanism census. Each trimmed unit whose rule has a CommandLine atom
is decided under each single modifier its profile uses (ENABLED = {m}), model v3, scope (i),
with the frozen decision procedure. Decisions (unit, m) are sorted by key and dealt round robin.

  python e15_single.py --rules DIR --models DIR --part K/M --out FILE \
      [--timeout 240] [--mem-gib 3] [--deadline EPOCH] [--limit N]

One record per decision: key, modifier, verdict, reason, seconds, and for EVADABLE the original,
witness, replay and mechanisms (as E0 records them). Private output (R39). Frozen code is called,
not modified; only the module-level ENABLED set is changed between decisions.
"""
import argparse, hashlib, json, os, resource, signal, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..")
for p in ("src", "experiments/robustness", "experiments/infinity"):
    sys.path.insert(0, os.path.join(ROOT, p))
from ruleproof import argfuscator as af, universal as uv  # noqa: E402
import exp_universal as eu  # noqa: E402
from stratify_l29 import has_cmdline_atom  # noqa: E402


class _TO(BaseException):
    pass


def main():
    ap = argparse.ArgumentParser()
    for k in ("--rules", "--models", "--out"):
        ap.add_argument(k, required=True)
    ap.add_argument("--part", default="0/1")
    ap.add_argument("--timeout", type=int, default=240)
    ap.add_argument("--mem-gib", type=float, default=3.0)
    ap.add_argument("--deadline", type=float, default=float("inf"))
    ap.add_argument("--limit", type=int, default=0, help="smoke tests only")
    a = ap.parse_args()
    K, M = map(int, a.part.split("/"))
    if a.mem_gib:
        lim = int(a.mem_gib * 2**30)
        resource.setrlimit(resource.RLIMIT_AS, (lim, lim))
    af.set_enabled("all")
    eu._load(a.models, a.rules, None)
    alld = []
    for path, title, tool, nprof in eu.tasks(a.models, a.rules):
        if not has_cmdline_atom(path):
            continue
        for q in eu.G["models"][tool]:
            key = [os.path.basename(path), title or "", tool, int(q.index), "trimmed"]
            for name, p in q.ordered():
                if q._uses(name, p):
                    alld.append((path, key, name))
    alld.sort(key=lambda d: json.dumps([d[1], d[2]]))
    print(f"all decisions: {len(alld)}; list sha256 "
          f"{hashlib.sha256(json.dumps([[d[1], d[2]] for d in alld]).encode()).hexdigest()[:16]}", flush=True)
    mine = [d for j, d in enumerate(alld) if j % M == K]
    if a.limit:
        mine = mine[:a.limit]
    print(f"part {K}/{M}: {len(mine)} decisions", flush=True)
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(_TO()))
    with open(a.out, "w", encoding="utf-8") as fh:
        for path, key, m in mine:
            rec = {"key": key, "modifier": m}
            if time.time() > a.deadline:
                rec.update(verdict="NOT_STARTED")
            else:
                rule = next(r for r in eu.G["rules"][path] if (r.title or "") == key[1])
                prof = next(q for q in eu.G["models"][key[2]] if q.index == key[3])
                af.ENABLED.clear(); af.ENABLED.add(m)
                t0 = time.time()
                signal.alarm(a.timeout)
                try:
                    r = uv.universal_robustness(rule, prof, key[2], domain="trimmed")
                    rec.update(verdict=r.verdict, reason=r.reason, valuations=r.valuations)
                    if r.verdict == uv.EVADABLE:
                        rec.update(original=r.original, witness=r.witness, replay=eu._replay(prof, r),
                                   mechanisms=eu.mechanisms(r.trace or {"identity": True}))
                except _TO:
                    rec.update(verdict="TIMEOUT", reason="timeout")
                except af.OutOfDomain as e:
                    rec.update(verdict="OUT_OF_DOMAIN", reason=str(e)[:200])
                except MemoryError:
                    rec.update(verdict="ERROR", reason="MemoryError")
                except Exception as e:  # noqa: BLE001
                    rec.update(verdict="ERROR", reason=f"{type(e).__name__}: {e}"[:300])
                finally:
                    signal.alarm(0)
                    af.set_enabled("all")
                rec["seconds"] = round(time.time() - t0, 2)
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n"); fh.flush()
    print("done", flush=True)


if __name__ == "__main__":
    main()
