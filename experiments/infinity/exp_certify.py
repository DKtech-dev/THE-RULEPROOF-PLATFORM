"""Certify OMEGA's universal verdicts with proof-carrying certificates (RULEPROOF INFINITY).

Research extension; supersedes nothing in the submitted manuscript.

Modes
  robust  every (rule, tool, profile, domain) that exp_universal.py found ROBUST: one
          certificate per realisable assignment group, verified by pcc/pcc-check. A group
          whose certificate cannot be built yields a counterexample of the over-approximating
          chain (tau+); it is re-checked against the exact generator (an exact counterexample
          would mean an unsound ROBUST verdict).
  least   every EVADABLE (rule, tool, profile, domain): the least repair L_v | tau+(L_v) of each
          group, certified (claim "least"); and, when OMEGA emitted a hardened rule, whether the
          hardened language contains the least repair (it must) and whether it is strictly
          larger (avoidable expansion), with a witness word.

Usage
  python exp_certify.py --mode robust --records OUT/universal/universal_records.jsonl \
      --rules SIGMA/rules/windows/process_creation --models ARGFUSCATOR/models --out OUT/cert
"""
from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing as mp
import os
import resource
import signal
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "experiments", "robustness"))
sys.path.insert(0, HERE)

import certify  # noqa: E402
from ruleproof import argfuscator as af, argfuscator_global as ag, pcert, sfa  # noqa: E402
from ruleproof import universal as uv  # noqa: E402

MEMORY = 5 * 1024 ** 3
G = {}


class _Timeout(BaseException):
    pass


def code_version():
    """git commit of the code this process runs, with a flag for uncommitted changes in src/ or
    experiments/ (every record carries it, so stale and corrected results cannot be mixed)."""
    import subprocess
    root = os.path.join(HERE, "..", "..")
    try:
        head = subprocess.run(["git", "-C", root, "rev-parse", "--short=12", "HEAD"],
                              capture_output=True, text=True, timeout=10).stdout.strip()
        dirty = subprocess.run(["git", "-C", root, "status", "--porcelain", "--", "src",
                                "experiments", "pcc"], capture_output=True, text=True,
                               timeout=10).stdout.strip()
        return head + ("+dirty" if dirty else "")
    except Exception:
        return "unknown"


def _alarm(*_):
    raise _Timeout()


def _profile(tool, pidx):
    """The profile with ArgFuscator index ``pidx`` (the index OMEGA records). Not the list
    position: for six tools (arp, at, curl, expand, ping, tar) the loaded list skips indices,
    and an earlier version that used the position certified the wrong profile."""
    for p in G["models"][tool]:
        if p.index == pidx:
            return p
    raise KeyError(f"{tool} has no profile with index {pidx}")


def load(rules_dir, models_dir):
    from exp_universal import compiled_rules
    G["models"] = af.load_models(models_dir)
    G["rules"] = {}
    for path, rule, err in compiled_rules(rules_dir):
        if rule is not None and not rule.error:
            G["rules"][(os.path.basename(path), rule.title or "")] = rule


def _rep(P, x):
    """A character string for a class word (the least character of each class)."""
    return "".join(chr(P.classes[k].iv[0][0]) for k in x)


def exact_recheck(rule, profile, tool, domain, phi, ev, P, cex):
    """Re-check a tau+ counterexample (a class word of the image not in L_v) with the exact
    generator. The class word is concretised with ONE representative (the least character of
    each class), so the outcome is 'EXACT' (a genuine counterexample: the ROBUST verdict would
    be unsound), 'SPURIOUS_FOR_REPRESENTATIVE' (this concretisation is not an exact output;
    another one might be), or 'NO_ORIGINAL' (no preimage for this concretisation). Only EXACT is
    conclusive (internal review finding 4)."""
    x = _rep(P, cex)
    Lv = uv.language(phi)
    L = Lv if domain == "all" else sfa.compact(sfa.intersect(Lv, uv.trimmed_commands()))
    Gm = ag.GlobalModel.of(profile, tool)
    langs = Gm.chain(L, multi_flip="exact")
    c = Gm.preimage(L, langs, x)
    if c is None:
        return {"exact": "NO_ORIGINAL_FOR_REPRESENTATIVE", "witness": None}
    v = uv._confirm(rule, profile, ev, rb_target(), c, x)
    return {"exact": "EXACT" if v is not None else "SPURIOUS_FOR_REPRESENTATIVE"}


def rb_target():
    from ruleproof import robustness as rb
    return rb.DEFAULT_TARGET


def task_robust(key, tool, pidx, domain, timeout):
    rule = G["rules"][key]
    profile = _profile(tool, pidx)
    out = {"rule": key[0], "title": key[1], "tool": tool, "profile": pidx, "domain": domain,
           "groups": []}
    t0 = time.time()
    for g in uv.phi_groups(rule):
        ev = g.event(rule)
        if ev is None:
            out["groups"].append({"outcome": "INFEASIBLE (solver, trusted)"})
            continue
        if ev == "unknown":
            out["groups"].append({"outcome": "SOLVER_UNKNOWN"})
            continue
        rec, objs = certify.certify_group(rule, profile, tool, domain, g.phi, chars=G.get("chars", False),
                                          meta={"rule": key[0], "tool": tool, "profile": pidx,
                                                "domain": domain})
        if rec["outcome"] == "COUNTEREXAMPLE":
            P = None
            # rebuild the partition for the representative characters (cheap)
            stages = certify.stage_sfts(profile, tool, domain)
            sets, singles, flip = certify.charsets(stages, [uv.language(g.phi)])
            P = pcert.Partition(sets, singles, flip)
            Lv = uv.language(g.phi)
            A = pcert.cnfa_of(Lv, P)
            ch = pcert.Chain(P, A, certify.convert(P, stages))
            _, cex = pcert.inclusion(ch.last, A)
            rec.update(exact_recheck(rule, profile, tool, domain, g.phi, ev, P, cex))
        out["groups"].append(rec)
    outs = [g["outcome"] for g in out["groups"]]
    out["verdict"] = ("CERTIFIED" if all(o.startswith("VERIFIED") or o.startswith("INFEASIBLE")
                                         for o in outs) else
                      "UNSOUND?" if any(g.get("exact") == "EXACT" for g in out["groups"]) else
                      "NOT_CERTIFIED")
    out["seconds"] = round(time.time() - t0, 2)
    return out


CLOSURE_MAX_CONFIGS = 100_000   # E3 budget: product configurations per stage (400k exhausted 5 GiB)
REFUTE_SAMPLES = 30             # E3 fallback: sampled words of tau+(L) tested exactly


def save_least(dirname, key, tool, pidx, domain, gi, g, text, outcome):
    """Store one group's least repair for later evaluation on events (E6-A1, detector rho):
    the class table and the NFA H exactly as written in the certificate, and the group's cubes
    over the non-command-line atoms. Returns the file name. Private output (names rules)."""
    import gzip
    import pickle
    classes, H, cur = [], None, None
    for line in text.splitlines():
        w = line.split()
        if not w:
            continue
        if w[0] == "class" and len(w) == 4:
            classes.append((int(w[1]), int(w[2]), int(w[3])))
        elif w[0] == "nfa" and w[1:] == ["H"]:
            cur = H = {"init": [], "fin": [], "edges": []}
        elif cur is not None:
            if w[0] == "end":
                cur = None
            elif w[0] == "i":
                cur["init"] = [int(x) for x in w[1:]]
            elif w[0] == "f":
                cur["fin"] = [int(x) for x in w[1:]]
            elif w[0] == "e":
                cur["edges"].append((int(w[1]), None if w[2] == "-" else w[2], int(w[3])))
    obj = {"key": list(key), "tool": tool, "profile": pidx, "domain": domain, "group": gi,
           "phi": repr(g.phi), "cubes": g.vals, "free": g.free, "classes": classes, "H": H,
           "outcome": outcome, "sha256": hashlib.sha256(text.encode()).hexdigest()}
    os.makedirs(dirname, exist_ok=True)
    name = hashlib.sha1(json.dumps([key[0], key[1], tool, pidx, domain]).encode()).hexdigest()[:16]
    fn = f"{name}_{gi}.pkl.gz"
    with gzip.open(os.path.join(dirname, fn), "wb") as fh:
        pickle.dump(obj, fh)
    return fn


def task_least(key, tool, pidx, domain, timeout, hyaml=None):
    rule = G["rules"][key]
    profile = _profile(tool, pidx)
    out = {"rule": key[0], "title": key[1], "tool": tool, "profile": pidx, "domain": domain,
           "groups": []}
    G["partial"] = out                   # reported, step by step, if the task dies later
    t0 = time.time()
    hrule = None
    if hyaml:
        try:
            hrule = load_yaml_rule(hyaml)
        except Exception as e:
            out["hardened_error"] = f"{type(e).__name__}: {e}"
    extra = (hrule.formula,) if hrule is not None else ()
    for g in uv.phi_groups(rule, extra=extra):
        ev = g.event(rule)
        if ev is None or ev == "unknown":
            out["groups"].append({"outcome": "INFEASIBLE" if ev is None else "SOLVER_UNKNOWN"})
            continue
        Lv = uv.language(g.phi)
        stages = certify.stage_sfts(profile, tool, domain)
        langs = [Lv]
        Hh = None
        if hrule is not None:
            Hh = uv.language(g.others[0])
            langs.append(Hh)
        sets, singles, flip = certify.charsets(stages, langs)
        P = pcert.Partition(sets, singles, flip)
        pcert.check_wf(P, [("restrict", m) for m in langs] + [obj for _, obj in stages])
        A = pcert.cnfa_of(Lv, P)
        sfts = certify.convert(P, stages)
        t1 = time.time()
        text, Hstar, ch = pcert.least_certificate(P, A, sfts, meta={
            "rule": key[0], "tool": tool, "profile": pidx, "domain": domain})
        rec = {"A_states": len(A), "image_states": len(ch.last), "least_states": len(Hstar),
               "classes": P.n if hasattr(P, "n") else None, "step": "least built",
               "wf_checked": True, "csft_checked": True}
        out["groups"].append(rec)
        rec["build_s"] = round(time.time() - t1, 2)
        rec["cert_bytes"] = len(text)
        rec["outcome"], rec["check_s"] = certify.check(text)
        if G.get("save_least"):
            rec["saved_least"] = save_least(G["save_least"], key, tool, pidx, domain,
                                            len(out["groups"]) - 1, g, text, rec["outcome"])
        del text
        rec["step"] = "least checked"
        robust_already = pcert.inclusion(ch.last, A)[0] is not None
        rec["already_robust_for_tau_plus"] = robust_already
        if Hh is not None:
            Hc = pcert.cnfa_of(Hh, P)
            ok_sub, w = pcert.inclusion(Hstar, Hc)
            rec["hardened_contains_least"] = ok_sub is not None
            if ok_sub is None:
                rec["least_word_missed_by_hardened"] = _rep(P, w)[:200]
            eq, w2 = pcert.inclusion(Hc, Hstar)
            rec["hardened_equals_least"] = eq is not None and ok_sub is not None
            if eq is None:
                rec["avoidable_expansion_example"] = _rep(P, w2)[:200]
                rec["avoidable_expansion_len"] = len(w2)
            rec["step"] = "hardened compared"
        if G.get("closure"):
            # E3 (T7): is the least one-shot repair closed under tau+?  Then it is also the
            # least repair against the iterated attacker.  Decided, not certified.
            t2 = time.time()
            try:
                ch2 = pcert.Chain(P, Hstar, sfts, max_configs=CLOSURE_MAX_CONFIGS)
                rec["least_closed"] = pcert.inclusion(ch2.last, Hstar)[0] is not None
                del ch2
                rec["step"] = "closure decided"
            except pcert.Budget as e:
                rec["least_closed"] = None
                rec["closure_budget"] = str(e)
                # one-sided fallback: sample words w of tau+(L), decide chain({w}) <= H exactly;
                # a failure is certified ('evadable' of H against itself = H not closed)
                import random
                t3 = time.time()
                try:
                    words = pcert.sample_words(ch.last, REFUTE_SAMPLES, random.Random(len(out["groups"])))
                    text, info = pcert.closure_refutation(P, Hstar, sfts, words,
                                                          max_configs=CLOSURE_MAX_CONFIGS)
                    rec["closure_refutation"] = info
                    if text is not None:
                        rec["closure_refutation_outcome"], rec["closure_refutation_check_s"] = \
                            certify.check(text)
                        if rec["closure_refutation_outcome"] == "VERIFIED evadable":
                            rec["least_closed"] = False
                except pcert.Budget as e2:
                    rec["closure_refutation"] = {"budget": str(e2)}
                rec["closure_refutation_s"] = round(time.time() - t3, 2)
            rec["closure_s"] = round(time.time() - t2, 2)
    out["seconds"] = round(time.time() - t0, 2)
    return out


def load_yaml_rule(text):
    import yaml
    from ruleproof import sigma as sg
    r = sg.compile_rule(yaml.safe_load(text))
    if r.error:
        raise ValueError(r.error)
    return r


def _child(conn, fn, args, timeout):
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(timeout)
    try:
        conn.send(fn(*args))
    except (_Timeout, MemoryError) as e:
        # free what the task held before pickling the report; keep its completed steps
        part = G.pop("partial", None)
        for k in ("rules", "models"):
            G.pop(k, None)
        import gc
        gc.collect()
        msg = {"error": "timeout" if isinstance(e, _Timeout) else "MemoryError",
               "args": [str(a) for a in args[:4]]}
        if part is not None:
            msg["partial_groups"] = part.get("groups", [])
        conn.send(msg)
    except Exception as e:
        conn.send({"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:],
                   "args": [str(a) for a in args[:4]]})
    conn.close()


def run_one(fn, args, timeout):
    a, b = mp.Pipe(False)
    p = mp.get_context("fork").Process(target=_child, args=(b, fn, args, timeout))
    p.start()
    b.close()
    res = None
    if a.poll(timeout + 60):
        try:
            res = a.recv()
        except EOFError:
            res = None
    p.join(5)
    if p.is_alive():
        p.kill()
    if res is None:
        res = {"error": f"worker died (exit {p.exitcode})", "args": [str(x) for x in args[:4]]}
    return res


def plan(records_path, mode):
    out = []
    for line in open(records_path, encoding="utf-8"):
        r = json.loads(line)
        hy = (r.get("hardening") or {}).get("yaml")
        for pr in r.get("profiles", []):
            for dom in uv.DOMAINS:
                d = pr.get(dom) or {}
                if mode == "robust" and d.get("verdict") == uv.ROBUST:
                    out.append(((r["rule"], r["title"]), r["tool"], pr["profile"], dom, None,
                                (len(pr.get("modelled", [])), d.get("seconds") or 0)))
                if mode == "least" and d.get("verdict") == uv.EVADABLE:
                    out.append(((r["rule"], r["title"]), r["tool"], pr["profile"], dom, hy,
                                (len(pr.get("modelled", [])), d.get("seconds") or 0)))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("robust", "least"), required=True)
    ap.add_argument("--records", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--domain", default="trimmed")
    ap.add_argument("--order", choices=("record", "small"), default="record",
                    help="small: fewest modelled modifiers first, then OMEGA's decision time "
                         "(a proxy for image size; used for E2 under the available compute)")
    ap.add_argument("--closure", action="store_true",
                    help="least mode: also decide whether the least repair is tau+-closed (E3)")
    ap.add_argument("--chars", action="store_true",
                    help="robust mode: PCC 2 certificates with character-level stages (E1c)")
    ap.add_argument("--save-least", metavar="DIR",
                    help="least mode: store each group's least repair (class table, NFA H, cubes) "
                         "for the rho detector of E6-A1 (exp_optc_fp.py --least DIR)")
    a = ap.parse_args(argv)
    G["save_least"] = a.save_least
    G["closure"] = a.closure
    G["chars"] = a.chars
    load(a.rules, a.models)
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, f"{a.mode}_records.jsonl")
    done = set()
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            r = json.loads(line)
            done.add(tuple(r.get("key", [])))
    todo = [t for t in plan(a.records, a.mode) if t[3] == a.domain or a.domain == "both"]
    if a.order == "small":
        todo.sort(key=lambda t: t[5])
    if a.limit:
        todo = todo[:a.limit]
    fn = task_robust if a.mode == "robust" else task_least
    version = code_version()
    with open(path, "a", encoding="utf-8") as fh:
        for i, (key, tool, pidx, dom, hy, _) in enumerate(todo):
            k = (key[0], key[1], tool, pidx, dom)
            if k in done:
                continue
            args = (key, tool, pidx, dom, a.timeout) + ((hy,) if a.mode == "least" else ())
            res = run_one(fn, args, a.timeout)
            res["key"] = list(k)
            res["code_version"] = version
            fh.write(json.dumps(res) + "\n")
            fh.flush()
            print(f"{i + 1}/{len(todo)} {k} {res.get('verdict') or res.get('error') or ''}",
                  flush=True)


if __name__ == "__main__":
    main()
