"""Grammar fuzzing of the portable-regex translator against independent engines (R3-1
follow-up, G17).

For random regexes over the syntax an emitter or a Sigma author may write (literals, escaped
punctuation, \\xHH / \\uXXXX escapes, non-ASCII characters, classes with ranges, negation and
shorthands, (?:...), alternation, ? * + {m} {m,} {m,n}, optional \\A, and constructs that must be
refused: $, \\v, (?i), {,n}, backreferences), the oracle is:

  Python `re` with re.ASCII on the ORIGINAL pattern  versus  RE2 and PCRE2 on the TRANSLATION,

compared on random strings rich in boundary characters (whitespace incl. \\v and \\x1c,
\\x85, NBSP, U+2028, Kelvin sign, long s, letters, digits, punctuation, trailing newlines).
RuleProof's parser is not part of the oracle. Reported: patterns translated, refused
(NotPortable), validate verdicts, and every engine disagreement on a translated pattern that
validate accepted (a translator soundness failure).

  python fuzz_translator_engines.py --trials 5000 --seed 1 --out DIR
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
from ruleproof import portable_regex as PR  # noqa: E402

BS = chr(92)
BOUNDARY = list("aAbBkKsSzZ09_ -/\\.:\"'^$") + ["\t", "\n", "\x0b", "\x0c", "\r", "\x1c", "\x85",
                                                "\xa0", " ", "K", "ſ", "ß",
                                                "İ", "ı", "–", "Ａ"]
LITS = list("abkKsSxyz09_") + [BS + c for c in ".-/\\()[]{}*+?|^"] + \
    [BS + "x41", BS + "x2d", BS + "u2013", BS + "u00df", "—", "İ", BS + "t", BS + "n"]
BAD = ["$", BS + "v", "(?i)", "{,2}", BS + "1", "a{ 1}"]


def rand_class(r):
    parts = []
    for _ in range(r.randint(1, 3)):
        k = r.random()
        if k < 0.3:
            parts.append(r.choice([BS + "s", BS + "S", BS + "d", BS + "D", BS + "w", BS + "W"]))
        elif k < 0.6:
            a, b = sorted(r.sample("abcxyzAKSZ019", 2))
            parts.append(a + "-" + b)
        elif k < 0.8:
            parts.append(r.choice([BS + "x20-" + BS + "x2f", BS + "u2010-" + BS + "u2015", BS + "-",
                                   BS + "]", BS + "\\", "/", "."]))
        else:
            parts.append(r.choice("akS_9"))
    return "[" + ("^" if r.random() < 0.3 else "") + "".join(parts) + "]"


def rand_regex(r, depth=0):
    items = []
    for _ in range(r.randint(1, 4)):
        k = r.random()
        if k < 0.45:
            a = r.choice(LITS)
        elif k < 0.75:
            a = rand_class(r)
        elif k < 0.9 and depth < 2:
            a = "(?:" + "|".join(rand_regex(r, depth + 1) for _ in range(r.randint(1, 3))) + ")"
        else:
            a = r.choice(LITS)
        q = r.random()
        if q < 0.15:
            a += r.choice(["?", "*", "+"])
        elif q < 0.25:
            a += r.choice(["{2}", "{1,}", "{0,2}", "{1,3}"])
        items.append(a)
    s = "".join(items)
    if depth == 0:
        if r.random() < 0.15:
            s = BS + "A" + s
        if r.random() < 0.1:
            s = s + r.choice(BAD)        # must be refused
    return s


def rand_string(r):
    return "".join(r.choice(BOUNDARY) for _ in range(r.randint(0, 8)))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=2000)
    ap.add_argument("--strings", type=int, default=60)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    import pcre2
    import re2
    r = random.Random(a.seed)
    C = collections.Counter()
    fails = []
    for _ in range(a.trials):
        p = rand_regex(r)
        try:
            py = re.compile(p, re.ASCII)
        except re.error:
            C["original invalid in Python"] += 1
            continue
        try:
            q = PR.translate(p)
        except PR.NotPortable:
            C["refused (NotPortable)"] += 1
            continue
        ok, _ = PR.validate(p, q)
        C["validate=" + str(ok)] += 1
        if ok is not True:
            continue
        try:
            e2, ep = re2.compile(q), pcre2.compile(q)
        except Exception as e:
            C["translation does not compile: " + type(e).__name__] += 1
            fails.append({"kind": "compile", "p": p, "q": q})
            continue
        for _ in range(a.strings):
            s = rand_string(r)
            ref = py.search(s) is not None
            g2 = e2.search(s) is not None
            try:
                m = ep.search(s)
            except Exception as e:
                # a PCRE2 backtracking/match limit is a resource refusal, not a different
                # verdict; it is counted and reported, never silently dropped
                C["pcre2 runtime limit: " + str(e)[:40]] += 1
                if len(fails) < 50:
                    fails.append({"kind": "pcre2-runtime", "p": p, "q": q, "s": s,
                                  "error": str(e)[:80]})
                continue
            gp = m is not None and m is not False
            C["strings compared"] += 1
            if g2 != ref or gp != ref:
                C["DISAGREEMENT"] += 1
                if len(fails) < 50:
                    fails.append({"p": p, "q": q, "s": s, "python_original": ref, "re2": g2,
                                  "pcre2": gp})
    os.makedirs(a.out, exist_ok=True)
    res = {"seed": a.seed, "trials": a.trials, "counts": dict(C), "failures": fails}
    json.dump(res, open(os.path.join(a.out, f"fuzz_translator_engines_seed{a.seed}.json"), "w"),
              indent=1, ensure_ascii=True)
    print(json.dumps({k: v for k, v in res.items() if k != "failures"}, indent=1))
    for f in fails[:5]:
        print(json.dumps(f, ensure_ascii=True))


if __name__ == "__main__":
    main()
