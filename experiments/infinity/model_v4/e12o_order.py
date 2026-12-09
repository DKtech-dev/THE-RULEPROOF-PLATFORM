#!/usr/bin/env python3
"""E12-O (registry): order independence of the non-trivial ROBUST verdicts under model v4.

  python e12o_order.py --v3 V3_RECORDS --v4r V4R_FIRST_TOKEN_RECORDS --rules DIR --models DIR \
      --out FILE [--timeout 900]

For each unit (scope (i): v3 ROBUST units with a CommandLine atom; scope (ii): V4-R
STILL_ROBUST units with a CommandLine atom) the frozen decision is re-run under v4
(exp_redecide_v4.apply_patches). Every term it finds robust is then tested:
  1. closure of marked(Lt ∩ domain) under all modifier stages (up to 4 rounds, fixpoint by
     inclusion); at a fixpoint, Erase(Respace(I)) ⊆ Lv gives ORDER_FREE;
  2. otherwise every permutation of the stages, each applied once: ORDER_FREE_PERM if all are
     included in Lv, ORDER_DEPENDENT if one is not, UNDECIDED on a resource limit.
Unit outcome: the weakest over its terms (ORDER_FREE > ORDER_FREE_PERM > UNDECIDED >
ORDER_DEPENDENT). A unit whose re-decision is not ROBUST is NOT_ROBUST_ON_RERUN.
"""
import argparse, itertools, json, os, resource, signal, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import exp_redecide_v4 as rd  # noqa: E402
rd.apply_patches()
sys.path.insert(0, os.path.join(HERE, "..", "..", "robustness"))
import exp_universal as eu  # noqa: E402
from ruleproof import universal as uv, sfa, argfuscator as af  # noqa: E402
from stratify_l29 import has_cmdline_atom  # noqa: E402

TERMS = []
_orig = uv._check_term


def _wrap(res, rule, profile, G, Lv, Lt, ev, target, domain):
    r = _orig(res, rule, profile, G, Lv, Lt, ev, target, domain)
    if r is None:
        TERMS.append((G, Lv, Lt, domain))
    return r


uv._check_term = _wrap
PHASE = {}            # amendment A1: how far a unit got, recorded on timeout
RANK = {"ORDER_FREE": 3, "ORDER_FREE_PERM": 2, "UNDECIDED": 1, "ORDER_DEPENDENT": 0}


class _TO(BaseException):
    pass


def _red(M):
    return sfa.reduce(M, rounds=1) if len(M) > 2000 else M


def finish(G, M):
    if hasattr(G, "respace"):
        M = sfa.image(M, G.respace)
    return sfa.image(M, G.erase)


def order_check(G, Lv, Lt, domain):
    L = Lt if domain == "all" else sfa.compact(sfa.intersect(Lt, uv.trimmed_commands()))
    I = G.marked(L)
    info = {"stages": [n for n, _ in G.stages]}
    PHASE["step"] = "closure"
    for k in range(4):
        PHASE["closure_round"] = k
        J = _red(sfa.union(I, *[sfa.image(I, D, multi_flip="over") for _, D in G.stages]))
        ok, _ = sfa.included(J, I)
        if ok is True:
            info["fixpoint_round"] = k
            ok2, _ = sfa.included(finish(G, I), Lv)
            if ok2 is True:
                return "ORDER_FREE", info
            info["fixpoint_not_included"] = ok2
            break
        if ok is None:
            info["closure_inconclusive"] = True
            break
        I = J
    else:
        info["no_fixpoint_in_4_rounds"] = True
    n = 0
    PHASE["step"] = "permutations"
    PHASE.update({k: v for k, v in info.items() if k != "stages"})
    for perm in itertools.permutations(G.stages):
        PHASE["permutations_checked"] = n
        M = G.marked(L)
        for _, D in perm:
            M = _red(sfa.image(M, D, multi_flip="over"))
        ok, x = sfa.included(finish(G, M), Lv)
        n += 1
        if ok is False:
            info["permutation"] = [nm for nm, _ in perm]
            info["permutations_checked"] = n
            return "ORDER_DEPENDENT", info
        if ok is None:
            info["permutations_checked"] = n
            return "UNDECIDED", info
    info["permutations_checked"] = n
    return "ORDER_FREE_PERM", info


def run_a1(a):
    """Amendment A1 (GitHub-hosted runners): units are rebuilt from a rule list, not read from
    private records. Every (rule, tool, profile, domain) unit of the listed rules, sorted and dealt
    round robin to the parts, is decided under v4 in scope (i) and, then, scope (ii); each ROBUST outcome is
    order-checked. Budgets: decision --decide-timeout, order check --timeout, each its own alarm.
    No step starts after --deadline (epoch seconds); such steps are recorded as NOT_STARTED."""
    import hashlib
    resource.setrlimit(resource.RLIMIT_AS, (int(a.mem_gib * 1024 ** 3),) * 2)
    want = {l.strip() for l in open(a.rules_list, encoding="utf-8") if l.strip() and not l.startswith("#")}
    eu._load(a.models, a.rules, None)
    p, n = (int(x) for x in a.part.split("/"))
    allu = []
    for path, title, tool, nprof in eu.tasks(a.models, a.rules):
        if os.path.basename(path) not in want:
            continue
        for q in eu.G["models"][tool]:                       # profile indices as the models give them
            for dom in ("trimmed", "all"):
                allu.append((path, [os.path.basename(path), title, tool, int(q.index), dom]))
    allu.sort(key=lambda u: json.dumps(u[1]))
    units = [u for j, u in enumerate(allu) if j % n == p]   # round robin: balanced parts
    print(f"all units: {len(allu)}; list sha256 "
          f"{hashlib.sha256(json.dumps([u[1] for u in allu]).encode()).hexdigest()[:16]}", flush=True)
    print(f"part {p}/{n}: {len(units)} units", flush=True)

    def alarm(*_):
        raise _TO()
    signal.signal(signal.SIGALRM, alarm)

    def step(fn, secs):
        if time.time() > a.deadline:
            return "NOT_STARTED", None
        signal.alarm(secs)
        try:
            return "OK", fn()
        except _TO:
            return "UNDECIDED", "timeout"
        except MemoryError:
            return "UNDECIDED", "MemoryError"
        except Exception as e:  # noqa: BLE001
            return "UNDECIDED", f"{type(e).__name__}: {e}"[:300]
        finally:
            signal.alarm(0)

    with open(a.out, "w", encoding="utf-8") as fh:
        for path, key in units:
            rule = next(r for r in eu.G["rules"][path] if (r.title or "") == key[1])
            prof = next(q for q in eu.G["models"][key[2]] if q.index == int(key[3]))
            for scope in ("i", "ii"):
                rec = {"scope": scope, "key": key, "amendment": "A1"}
                t0 = time.time()
                TERMS.clear(); PHASE.clear(); PHASE["step"] = "decide"
                st, res = step(lambda: uv.universal_robustness(rule, prof, key[2] if scope == "i" else None,
                                                               domain=key[4]), a.decide_timeout)
                rec["decide_seconds"] = round(time.time() - t0, 2)
                if st != "OK":
                    rec["verdict"] = st; rec["outcome"] = "NOT_STARTED" if st == "NOT_STARTED" else "UNDECIDED"
                    rec["why"] = res; rec["phase"] = dict(PHASE)
                else:
                    rec["verdict"] = res.verdict
                    if res.verdict != uv.ROBUST:
                        rec["outcome"] = "NOT_ROBUST"
                    else:
                        terms = list(TERMS); outs = []
                        t1 = time.time()
                        for (G, Lv, Lt, dom) in terms:
                            PHASE.clear()
                            st2, r2 = step(lambda: order_check(G, Lv, Lt, dom), a.timeout)
                            if st2 == "OK":
                                outs.append({"outcome": r2[0], **r2[1]})
                            else:
                                outs.append({"outcome": "NOT_STARTED" if st2 == "NOT_STARTED" else "UNDECIDED",
                                             "why": r2, "phase": dict(PHASE)})
                        rec["order_seconds"] = round(time.time() - t1, 2)
                        rec["terms"] = outs
                        rk = dict(RANK, NOT_STARTED=1)
                        rec["outcome"] = min((t["outcome"] for t in outs), key=lambda o: rk[o]) if outs else "ORDER_FREE"
                        if not outs:
                            rec["note"] = "no term reached the inclusion check (every group trivially robust or skipped)"
                rec["seconds"] = round(time.time() - t0, 2)
                fh.write(json.dumps(rec, ensure_ascii=True) + "\n"); fh.flush()
                print(scope, key[2], key[3], key[4], rec.get("verdict"), rec["outcome"], rec["seconds"], flush=True)
    print("done", flush=True)


def main():
    ap = argparse.ArgumentParser()
    for k in ("--rules", "--models", "--out"):
        ap.add_argument(k, required=True)
    for k in ("--v3", "--v4r"):                   # original mode (A0) only
        ap.add_argument(k)
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--rules-list", help="amendment A1: rebuild units from these rule files")
    ap.add_argument("--part", default="0/1")
    ap.add_argument("--decide-timeout", type=int, default=900)
    ap.add_argument("--deadline", type=float, default=float("inf"))
    ap.add_argument("--mem-gib", type=float, default=3.0)
    a = ap.parse_args()
    if a.rules_list:
        af.set_enabled("all")
        return run_a1(a)
    resource.setrlimit(resource.RLIMIT_AS, (3 * 1024 ** 3, 3 * 1024 ** 3))
    af.set_enabled("all")
    eu._load(a.models, a.rules, None)
    byname = {(os.path.basename(p), r.title or ""): r for p, rs in eu.G["rules"].items() for r in rs}
    cl = {}
    units = []
    for l in open(a.v3, encoding="utf-8"):
        r = json.loads(l)
        if r["rule"] not in cl:
            cl[r["rule"]] = has_cmdline_atom(os.path.join(a.rules, r["rule"]))
        if not cl[r["rule"]]:
            continue
        for p in r.get("profiles", []):
            for dom in ("trimmed", "all"):
                if (p.get(dom) or {}).get("verdict") == "ROBUST":
                    units.append(("i", [r["rule"], r["title"], r["tool"], int(p["profile"]), dom]))
    for l in open(a.v4r, encoding="utf-8"):
        r = json.loads(l)
        k = r["key"]
        if r.get("outcome") == "STILL_ROBUST":
            if k[0] not in cl:
                cl[k[0]] = has_cmdline_atom(os.path.join(a.rules, k[0]))
            if cl[k[0]]:
                units.append(("ii", k))
    print(f"{len(units)} units", flush=True)

    def alarm(*_):
        raise _TO()
    signal.signal(signal.SIGALRM, alarm)
    with open(a.out, "w", encoding="utf-8") as fh:
        for scope, key in units:
            rule = byname[(key[0], key[1])]
            prof = next(q for q in eu.G["models"][key[2]] if q.index == int(key[3]))
            rec = {"scope": scope, "key": key}
            t0 = time.time()
            TERMS.clear()
            signal.alarm(a.timeout)
            try:
                res = uv.universal_robustness(rule, prof, key[2] if scope == "i" else None, domain=key[4])
                if res.verdict != uv.ROBUST:
                    rec["outcome"] = "NOT_ROBUST_ON_RERUN"; rec["rerun_verdict"] = res.verdict
                else:
                    outs = []
                    for (G, Lv, Lt, dom) in TERMS:
                        o, info = order_check(G, Lv, Lt, dom)
                        outs.append({"outcome": o, **info})
                    rec["terms"] = outs
                    rec["outcome"] = min((t["outcome"] for t in outs), key=lambda o: RANK[o]) if outs else "ORDER_FREE"
                    if not outs:
                        rec["note"] = "no term reached the inclusion check (every group trivially robust or skipped)"
            except _TO:
                rec["outcome"] = "UNDECIDED"; rec["why"] = "timeout"
            except MemoryError:
                rec["outcome"] = "UNDECIDED"; rec["why"] = "MemoryError"
            except Exception as e:  # noqa: BLE001
                rec["outcome"] = "UNDECIDED"; rec["why"] = f"{type(e).__name__}: {e}"[:300]
            finally:
                signal.alarm(0)
            rec["seconds"] = round(time.time() - t0, 2)
            fh.write(json.dumps(rec, ensure_ascii=True) + "\n"); fh.flush()
            print(scope, key[4], rec["outcome"], rec["seconds"], flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
