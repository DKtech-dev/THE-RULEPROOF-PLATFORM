#!/usr/bin/env python3
"""Bind exported RuleProof certificates to their Sigma rules, independently.

For every <id>.pcc.gz with its <id>.json next to it:
  1. compile the rule (binder.py) and, for every cube of the group, the language L_v of command
     lines on which the rule holds (strong Kleene evaluation; the atoms a cube does not mention
     must not matter, checked on the domain, with an exact fallback);
  2. check that all cubes give the same language on the domain;
  3. decide L_v = L(A_cert) at the character level on the domain (FORMAL_CONTRACT §1), where
     L(A_cert) = {w : the class sequence of w (class table) is accepted by A}.
Outcomes: BOUND, MISMATCH (with a shortest distinguishing string), UNSUPPORTED, ERROR.

usage: run_binder.py --certs DIR --rules DIR --out FILE.jsonl [--timeout S] [--only ID]
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import resource
import signal
import sys
import time
import traceback
from collections import deque
from itertools import product as iproduct

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import binder  # noqa: E402
from binder import Rule, Unsupported, load_rule, domain_charsets, domain_dfa  # noqa: E402
from certread import read_cert  # noqa: E402
from fa import Partition, complement, d_and, d_or, shortest_accepted  # noqa: E402

MAX_FREE_ENUM = 10


class Timeout(Exception):
    pass


def _alarm(_s, _f):
    raise Timeout()


def word_info(cps):
    return {"codepoints": cps, "hex": [f"U+{c:04X}" for c in cps],
            "text": "".join(chr(c) for c in cps)}


def rep_word(part, syms, prefer=binder.BMP):
    return [part.rep(a, prefer) for a in syms]


# ------------------------------------------------------------------ per-rule compilation cache

class RuleCtx:
    def __init__(self, path):
        self.path = path
        self.rule = Rule(load_rule(path))
        sets = self.rule.charsets() | domain_charsets()
        self.part = Partition(sets)
        self.dfas = self.rule.compile(self.part)
        self.k = self.part.size
        self.dom = {}
        self.cube_cache = {}

    def domain(self, name):
        if name not in self.dom:
            self.dom[name] = domain_dfa(self.part, name)
        return self.dom[name]

    def cube_language(self, cube, domain):
        """Returns (L, info): L the DFA of the language; info about cube determinacy."""
        key = (tuple(sorted(cube.items())), domain)
        if key in self.cube_cache:
            return self.cube_cache[key]
        D = self.domain(domain)
        T, F = self.rule.kleene(cube, self.dfas, self.k)
        U = d_and(complement(T), complement(F))
        info = {"kleene_determinate_on_domain": True}
        w = shortest_accepted([U, D], lambda a: a[0] and a[1], self.k)
        L = T
        if w is not None:
            info["kleene_determinate_on_domain"] = False
            info["kleene_undetermined_witness"] = word_info(rep_word(self.part, w))
            free = sorted(t for t in self.rule.ext_atoms_in_formula() if t not in cube)
            if len(free) > MAX_FREE_ENUM:
                info["exact_check"] = f"skipped: {len(free)} free atoms"
                info["determinate"] = None
            else:
                Lmin = Lmax = None
                for bits in iproduct([False, True], repeat=len(free)):
                    fv = dict(zip(free, bits))
                    Ti, _Fi = self.rule.kleene(cube, self.dfas, self.k, free_value=fv)
                    Lmin = Ti if Lmin is None else d_and(Lmin, Ti)
                    Lmax = Ti if Lmax is None else d_or(Lmax, Ti)
                w2 = shortest_accepted([Lmin, Lmax, D], lambda a: a[2] and a[0] != a[1], self.k)
                info["exact_free_atoms"] = len(free)
                info["determinate"] = w2 is None
                if w2 is not None:
                    info["free_atoms_matter_witness"] = word_info(rep_word(self.part, w2))
                L = Lmin
        else:
            info["determinate"] = True
        self.cube_cache[key] = (L, info)
        return L, info


# ------------------------------------------------------------------ comparison with A

def compare_with_cert(ctx: RuleCtx, L, cert, domain):
    """BFS over (binder DFA state, subset of A, domain state) on the joint alphabet of
    (binder symbol, certificate class) pairs. Returns the shortest in-domain distinguishing
    word and the shortest one over all of Sigma*."""
    part = ctx.part
    D = ctx.domain(domain)
    table = cert["table"]
    A = cert["A"]
    # joint alphabet
    bounds = set(part.bounds[:-1])
    for lo, _hi, _k in table:
        bounds.add(lo)
    import bisect
    tlo = [x[0] for x in table]
    pairs = {}
    for b in sorted(bounds):
        r = part.sym_of_cp(b)
        c = table[bisect.bisect_right(tlo, b) - 1][2]
        if (r, c) not in pairs:
            pairs[(r, c)] = b
    plist = sorted(pairs.items(), key=lambda kv: kv[1])
    syms = [(r, c) for (r, c), _b in plist]
    reps = [b for _rc, b in plist]
    memo = {}

    def stepA(S, c):
        key = (S, c)
        r = memo.get(key)
        if r is None:
            nxt = set()
            for q in S:
                for m, d in A.out[q]:
                    if (m >> c) & 1:
                        nxt.add(d)
            r = memo[key] = A.closure(nxt)
        return r

    accA = {}

    def acc_a(S):
        v = accA.get(S)
        if v is None:
            v = accA[S] = bool(S & A.fin)
        return v

    start = (L.start, A.closure(A.init), D.start)
    parent = {start: None}
    dq = deque([start])
    first_full = None
    first_dom = None
    nstates = 0

    def path(st):
        w = []
        while parent[st] is not None:
            prev, i = parent[st]
            w.append(reps[i])
            st = prev
        return w[::-1]

    while dq:
        st = dq.popleft()
        nstates += 1
        qb, S, qd = st
        ab, aa = L.accept[qb], acc_a(S)
        if ab != aa:
            if first_full is None:
                first_full = (path(st), ab, aa)
            if D.accept[qd] and first_dom is None:
                first_dom = (path(st), ab, aa)
                break
        rowb, rowd = L.trans[qb], D.trans[qd]
        for i, (r, c) in enumerate(syms):
            nx = (rowb[r], stepA(S, c), rowd[r])
            if nx not in parent:
                parent[nx] = (st, i)
                dq.append(nx)
    return first_dom, first_full, nstates, len(syms)


# ------------------------------------------------------------------ one certificate

def bind_certificate(cert_path, meta, rules_dir, ctx_cache):
    rec = {"id": meta.get("id"), "rule": meta.get("rule"), "tool": meta.get("tool"),
           "profile": meta.get("profile"), "group": meta.get("group"),
           "domain": meta.get("domain"), "producer_outcome": meta.get("outcome")}
    t0 = time.time()
    rule_path = os.path.join(rules_dir, meta["rule"])
    if not os.path.exists(rule_path):
        hits = glob.glob(os.path.join(rules_dir, "**", meta["rule"]), recursive=True)
        if not hits:
            rec.update(outcome="ERROR", detail="rule file not found")
            return rec
        rule_path = hits[0]
    try:
        if rule_path not in ctx_cache:
            ctx_cache.clear()   # keep memory bounded: one rule at a time
            ctx_cache[rule_path] = RuleCtx(rule_path)
        ctx = ctx_cache[rule_path]
    except Unsupported as e:
        rec.update(outcome="UNSUPPORTED", construct=str(e), seconds=round(time.time() - t0, 3))
        return rec
    t1 = time.time()
    rule = ctx.rule
    rec["binder"] = {"cl_atoms": len(rule.cl_atoms), "other_atoms": len(rule.other_atoms),
                     "symbols": ctx.k, "atom_dfa_states": [d.n for d in ctx.dfas],
                     "unicode": binder.UNICODE_VERSION}
    domain = meta.get("domain") or "trimmed"
    # cubes: id -> bool  ==>  text -> bool
    atoms = meta.get("atoms", {})
    text_of = {}
    for aid, txt in atoms.items():
        text_of[aid] = txt
    notes = []
    # structural cross-check (and fallback when the metadata has no source texts)
    struct_disagree = []
    for cube in meta.get("cubes", []):
        for aid in cube:
            st = rule.struct_keys.get(aid)
            if aid not in text_of:
                if st is not None:
                    text_of[aid] = st
                    rec["atom_matching"] = "structural (metadata has no atom texts)"
            elif st is not None and st != text_of[aid]:
                struct_disagree.append((aid[:80], text_of[aid], st))
    if struct_disagree:
        rec["struct_key_disagreements"] = struct_disagree[:10]
    cubes = []
    for cube in meta.get("cubes", []):
        c = {}
        for aid, v in cube.items():
            txt = text_of.get(aid)
            if txt is None:
                notes.append(f"cube atom id without text: {aid[:80]}")
                continue
            if txt in c and c[txt] != v:
                notes.append(f"conflicting values for atom text {txt}")
            c[txt] = v
        cubes.append(c)
    rule_texts = set(rule.other_atoms)
    meta_texts = set(text_of.values())
    cl_texts = {a.text for a in rule.cl_atoms}
    unknown = sorted(t for c in cubes for t in c if t not in rule_texts)
    if unknown:
        rec["cube_atoms_not_in_rule"] = sorted(set(unknown))
    missing = sorted(t for t in rule_texts if t not in meta_texts)
    if missing:
        rec["rule_atoms_not_in_metadata"] = missing
    cl_in_cubes = sorted({t for c in cubes for t in c if t in cl_texts})
    if cl_in_cubes:
        rec["commandline_atoms_in_cubes"] = cl_in_cubes
    if notes:
        rec["notes"] = notes[:20]
    if not cubes:
        rec.update(outcome="ERROR", detail="no cubes")
        return rec
    # languages per cube
    langs = []
    infos = []
    for c in cubes:
        L, info = ctx.cube_language(c, domain)
        langs.append(L)
        infos.append(info)
    rec["cubes"] = len(cubes)
    undet = [i for i, inf in enumerate(infos) if inf.get("determinate") is not True]
    rec["cube_info"] = [inf for inf in infos if not inf["kleene_determinate_on_domain"]][:5]
    D = ctx.domain(domain)
    group_ok = True
    for i in range(1, len(langs)):
        w = shortest_accepted([langs[0], langs[i], D], lambda a: a[2] and a[0] != a[1], ctx.k)
        if w is not None:
            group_ok = False
            cps = rep_word(ctx.part, w)
            rec.setdefault("group_mismatch", []).append(
                {"cube": i, "witness": word_info(cps), "in_cube0": langs[0].accept[_run(langs[0], w)],
                 "in_cube_i": langs[i].accept[_run(langs[i], w)]})
    t2 = time.time()
    cert = read_cert(cert_path)
    rec["claim"] = " ".join(cert["claim"][:2])
    rec["cert"] = {"classes": cert["classes"], "class_intervals": len(cert["table"]),
                   "A_states": cert["A"].n}
    t3 = time.time()
    first_dom, first_full, nst, nsym = compare_with_cert(ctx, langs[0], cert, domain)
    t4 = time.time()
    rec["product_states"] = nst
    rec["joint_symbols"] = nsym
    rec["full_sigma_equal"] = first_full is None
    if first_full is not None:
        w, ab, aa = first_full
        rec["full_sigma_witness"] = dict(word_info(w), in_binder=ab, in_cert=aa)
    rec["timing"] = {"compile": round(t1 - t0, 3), "cubes": round(t2 - t1, 3),
                     "read_cert": round(t3 - t2, 3), "compare": round(t4 - t3, 3),
                     "total": round(t4 - t0, 3)}
    rec["seconds"] = round(t4 - t0, 3)
    problems = []
    if first_dom is not None:
        w, ab, aa = first_dom
        s = "".join(chr(c) for c in w)
        oracle = rule.matches(cubes[0], s)
        rec["witness"] = dict(word_info(w), in_binder=ab, in_cert=aa, direct_matcher=oracle,
                              length=len(w))
        problems.append("L_binder != L(A) on the domain")
    if not group_ok:
        problems.append("cubes of the group induce different languages")
    if undet:
        problems.append(f"cube(s) {undet} do not determine the language (free atoms matter)")
    if problems:
        rec["outcome"] = "MISMATCH"
        rec["detail"] = "; ".join(problems)
    else:
        rec["outcome"] = "BOUND"
    return rec


def _run(d, w):
    q = d.start
    for a in w:
        q = d.trans[q][a]
    return q


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--certs", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--only", action="append")
    ap.add_argument("--resume", action="store_true", help="skip ids already in --out")
    ap.add_argument("--mem-gb", type=float, default=1.9)
    a = ap.parse_args(argv)
    lim = int(a.mem_gb * (1 << 30))
    resource.setrlimit(resource.RLIMIT_AS, (lim, lim))
    signal.signal(signal.SIGALRM, _alarm)
    done = set()
    if a.resume and os.path.exists(a.out):
        with open(a.out) as fh:
            for line in fh:
                try:
                    done.add(json.loads(line)["id"])
                except Exception:  # noqa: BLE001
                    pass
    metas = sorted(glob.glob(os.path.join(a.certs, "*.json")))
    # group by rule so that the per-rule compilation is reused
    items = []
    for mp in metas:
        with open(mp) as fh:
            meta = json.load(fh)
        cid = meta.get("id") or os.path.basename(mp)[:-5]
        meta["id"] = cid
        if a.only and cid not in a.only:
            continue
        if cid in done:
            continue
        cp = mp[:-5] + ".pcc.gz"
        if not os.path.exists(cp):
            continue
        items.append((meta.get("rule", ""), cid, cp, meta))
    items.sort()
    ctx_cache = {}
    counts = {}
    with open(a.out, "a" if a.resume else "w") as out:
        for _r, cid, cp, meta in items:
            t0 = time.time()
            signal.alarm(a.timeout)
            try:
                rec = bind_certificate(cp, meta, a.rules, ctx_cache)
            except Timeout:
                rec = {"id": cid, "rule": meta.get("rule"), "outcome": "ERROR",
                       "detail": f"timeout {a.timeout}s"}
                ctx_cache.clear()
            except MemoryError as e:
                rec = {"id": cid, "rule": meta.get("rule"), "outcome": "ERROR",
                       "detail": f"memory: {e}"}
                ctx_cache.clear()
            except Exception as e:  # noqa: BLE001
                rec = {"id": cid, "rule": meta.get("rule"), "outcome": "ERROR",
                       "detail": f"{type(e).__name__}: {e}",
                       "trace": traceback.format_exc()[-2000:]}
            finally:
                signal.alarm(0)
            rec.setdefault("seconds", round(time.time() - t0, 3))
            counts[rec["outcome"]] = counts.get(rec["outcome"], 0) + 1
            out.write(json.dumps(rec, ensure_ascii=True) + "\n")
            out.flush()
            print(f"{cid} {rec['outcome']} {rec.get('seconds')}s "
                  f"{rec.get('detail', rec.get('construct', ''))}", flush=True)
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
