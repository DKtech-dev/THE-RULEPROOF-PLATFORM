"""Brute-force re-check of the Proposition A conditions (ClassAbs.v `wf`) on the real corpus.

A second implementation of `pcert.check_wf`, written differently: it materialises the class of
every code point 0..MAXCP as an array, evaluates every guard, label and set output as a mask
over all code points, and the JavaScript case flip as an array of targets, and checks the
conditions of ClassAbs.v `wf_tr` pointwise:

- guards, automaton labels and set outputs: g c = memi (cls c) G, i.e. the mask is constant on
  every class;
- string outputs: every character written is a singleton class;
- flips with a class output (OSet Y or OCopy): for each guarded class k, every character of k
  maps into one class j (class-uniform), and every character of j has a preimage in k (onto);
  or every character of k flips to the same multi-character word made of singleton classes
  (the producer writes it as a chain of singleton sets).

It shares no code with pcert.check_wf, _flip_refine or _flip_word (only the Partition object,
the transducers under test and the raw case table). One pair (tool, profile) per tool profile,
on the trimmed domain, as wf_corpus.py.

    python wf_bruteforce.py <scratch> <records.jsonl> <out.json>
"""
import collections
import json
import os
import resource
import sys
import time

import numpy as np

resource.setrlimit(resource.RLIMIT_AS, (6 << 30, 6 << 30))
R = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path[:0] = [R + "/experiments/infinity", R + "/experiments/robustness", R + "/src"]
import certify  # noqa: E402
import exp_certify as ec  # noqa: E402
from ruleproof import pcert, sfa, universal as uv  # noqa: E402
from ruleproof.charset import MAXCP  # noqa: E402

N = MAXCP + 1


class BFError(Exception):
    pass


def class_array(P):
    a = np.full(N, -1, dtype=np.int64)
    for k, c in enumerate(P.classes):
        for lo, hi in c.iv:
            if (a[lo:hi + 1] != -1).any():
                raise BFError("classes overlap")
            a[lo:hi + 1] = k
    if (a == -1).any():
        raise BFError("classes do not cover the code space")
    return a


def mask(cs):
    m = np.zeros(N, dtype=bool)
    for lo, hi in cs.iv:
        m[lo:hi + 1] = True
    return m


def flip_arrays():
    t = sfa.js_tables()["flip"]
    tgt = np.arange(N, dtype=np.int64)
    word = {}
    for k, v in t.items():
        if len(v) == 1:
            tgt[k] = ord(v)
        else:
            tgt[k] = -1
            word[k] = v
    return tgt, word


def check(P, stages, tgt, word):
    cls = class_array(P)
    nk = len(P.classes)
    size = np.bincount(cls, minlength=nk)
    if (size == 0).any():
        raise BFError("empty class")
    cache = {}

    def classes_of(cs, what):
        key = tuple(cs.iv)
        if key in cache:
            return cache[key]
        m = mask(cs)
        inside = np.bincount(cls[m], minlength=nk)
        meet = np.nonzero(inside)[0]
        if (inside[meet] != size[meet]).any():
            raise BFError(f"{what} is not constant on a class")
        cache[key] = set(int(k) for k in meet)
        return cache[key]

    members = {}

    def mem(k):
        if k not in members:
            members[k] = np.nonzero(cls == k)[0]
        return members[k]

    flipped = {}

    def flip_ok(k):
        if k in flipped:
            return
        c = mem(k)
        t = tgt[c]
        if (t == -1).any():
            ws = {word.get(int(x)) for x in c}
            if len(ws) != 1 or None in ws:
                raise BFError(f"class {k}: multi-character flip not uniform")
            for ch in next(iter(ws)):
                if size[cls[ord(ch)]] != 1:
                    raise BFError(f"class {k}: flip word writes a non-singleton class")
            flipped[k] = "word"
            return
        js = np.unique(cls[t])
        if len(js) != 1:
            raise BFError(f"class {k}: flip image meets {len(js)} classes")
        j = int(js[0])
        img = np.unique(t)
        if len(img) != size[j]:          # img is inside class j; onto iff it has all of it
            raise BFError(f"class {k}: flip not onto class {j}")
        flipped[k] = j

    n = collections.Counter()
    for kind, obj in stages:
        if kind == "restrict":
            for s in range(len(obj)):
                for cs, _ in obj.trans[s]:
                    classes_of(cs, "label")
                    n["labels"] += 1
            continue
        for row in obj.trans:
            for guard, o, _ in row:
                n["transitions"] += 1
                meet = classes_of(guard, "guard") if guard is not None else set()
                if o[0] == "set":
                    classes_of(o[1], "set output")
                elif o[0] == "str":
                    for ch in o[1]:
                        if size[cls[ord(ch)]] != 1:
                            raise BFError("string output writes a non-singleton class")
                        n["string_chars"] += 1
                elif o[0] == "flip":
                    for k in meet:
                        flip_ok(k)
                        n["flip_classes"] += 1
    return dict(n)


def main():
    SP, records, outp = sys.argv[1:4]
    ec.load(SP + "/ext/sigma/rules/windows/process_creation", SP + "/ext/argfuscator/models")
    plan = ec.plan(records, "robust") + ec.plan(records, "least")
    plan = [t for t in plan if t[3] == "trimmed"]
    seen, todo = set(), []
    for t in plan:
        if (t[1], t[2]) not in seen:
            seen.add((t[1], t[2]))
            todo.append(t)
    tgt, word = flip_arrays()
    res, out = collections.Counter(), []
    for key, tool, pidx, dom, _hy, _ in todo:
        rule = ec.G["rules"][key]
        prof = ec._profile(tool, pidx)
        t0 = time.time()
        row = {"tool": tool, "profile": pidx}
        try:
            stages = certify.stage_sfts(prof, tool, dom)
            g = next(iter(uv.phi_groups(rule)))
            Lv = uv.language(g.phi)
            sets, singles, flip = certify.charsets(stages, [Lv])
            P = pcert.Partition(sets, singles, flip)
            st = [("restrict", Lv)] + [obj for _, obj in stages]
            # both implementations on the same objects; they must agree
            try:
                pcert.check_wf(P, st)
                interval = "pass"
            except pcert.WFError as e:
                interval = "WFError: " + str(e)
            try:
                row.update(check(P, st, tgt, word))
                brute = "pass"
            except BFError as e:
                brute = "BFError: " + str(e)
            row.update(classes=P.n, check_wf=interval, bruteforce=brute,
                       agree=(interval == "pass") == (brute == "pass"))
            res["agree" if row["agree"] else "DISAGREE"] += 1
            res["both pass" if interval == brute == "pass" else "not both pass"] += 1
        except Exception as e:
            row["error"] = f"{type(e).__name__}: {e}"[:200]
            res["error"] += 1
        row["s"] = round(time.time() - t0, 2)
        out.append(row)
        print(json.dumps(row), flush=True)
    json.dump({"counts": dict(res), "per_tool_profile": out}, open(outp, "w"), indent=1)
    print(dict(res))


if __name__ == "__main__":
    main()
