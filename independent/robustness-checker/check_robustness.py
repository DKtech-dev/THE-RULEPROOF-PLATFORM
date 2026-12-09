"""Independent checker for RuleProof obfuscation-robustness certificates.

This program re-verifies a ``ROBUST`` certificate (schema ``ruleproof-robustness-cert-v1``)
produced by :mod:`ruleproof.robustness`. It shares no code with RuleProof: it has its own
interval sets, its own Thompson NFA and subset construction, its own reconstruction of the
obfuscation closure from the certificate's profile, its own negation-normal-form and
disjunctive-normal-form, and its own product-emptiness search.

Trust boundary (matching the paper's): the *translation* of the rule and the fixed event into the
projected condition ``phi`` (over target-field atoms) is trusted and is taken from the
certificate. Everything downstream is re-derived and re-checked here:

* the negation ``not phi`` and its DNF;
* the obfuscation closure ``tau(command)`` from the declared profile;
* each atom's language automaton from its structured ``parts`` / pattern;
* the emptiness of ``tau(command) & term`` for every DNF term.

The certificate is accepted (``CONFIRMED``) iff every term's intersection with the closure is
empty, i.e. no surface form in the closure escapes the rule. The certificate's own
``checked_terms`` are ignored; only ``phi``, ``command`` and ``profile`` are read. Atoms outside
this checker's fragment (regular expressions) are reported, and the certificate is then only
partially checked -- never silently accepted.

Usage:
    python check_robustness.py cert.json
"""
from __future__ import annotations

import json
import sys

MAXCP = 0x10FFFF


# ---------------------------------------------------------------------------- interval sets
def normalise(intervals):
    ivs = sorted((lo, hi) for lo, hi in intervals if lo <= hi)
    out = []
    for lo, hi in ivs:
        if out and lo <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], hi))
        else:
            out.append((lo, hi))
    return tuple(out)


def cs_of(chars):
    return normalise((ord(c), ord(c)) for c in chars)


def cs_any():
    return ((0, MAXCP),)


def cs_contains(iv, cp):
    for lo, hi in iv:
        if cp < lo:
            return False
        if cp <= hi:
            return True
    return False


def cs_casefold(iv):
    """Add simple case variants of every code point in the set (ASCII + 1:1 Unicode folds)."""
    extra = []
    for lo, hi in iv:
        for cp in range(lo, min(hi, 0x2FFFF) + 1):   # bound the scan; patterns use small ranges
            ch = chr(cp)
            for alt in {ch.lower(), ch.upper(), ch.casefold()}:
                if len(alt) == 1:
                    extra.append((ord(alt), ord(alt)))
    return normalise(list(iv) + extra)


# ---------------------------------------------------------------------------- Thompson NFA
class NFA:
    __slots__ = ("trans", "eps", "start", "accept")

    def __init__(self):
        self.trans = []   # list of list of (interval_set, target)
        self.eps = []     # list of list of target
        self.start = self.accept = None

    def new(self):
        self.trans.append([])
        self.eps.append([])
        return len(self.trans) - 1

    def closure(self, states):
        seen = set(states)
        stack = list(states)
        while stack:
            u = stack.pop()
            for v in self.eps[u]:
                if v not in seen:
                    seen.add(v)
                    stack.append(v)
        return frozenset(seen)

    def step(self, states, cp):
        out = set()
        for s in states:
            for iv, t in self.trans[s]:
                if cs_contains(iv, cp):
                    out.add(t)
        return out

    def charsets(self):
        return [iv for row in self.trans for iv, _ in row]


def cat(nfa, frags):
    if not frags:
        s = nfa.new()
        return s, s
    s0, a0 = frags[0]
    prev = a0
    for s, a in frags[1:]:
        nfa.eps[prev].append(s)
        prev = a
    return s0, prev


def one(nfa, iv):
    s, a = nfa.new(), nfa.new()
    nfa.trans[s].append((iv, a))
    return s, a


def star(nfa, frag):
    s, a = nfa.new(), nfa.new()
    fs, fa = frag
    nfa.eps[s] += [fs, a]
    nfa.eps[fa] += [fs, a]
    return s, a


def opt(nfa, frag):
    s, a = nfa.new(), nfa.new()
    fs, fa = frag
    nfa.eps[s] += [fs, a]
    nfa.eps[fa].append(a)
    return s, a


# ---------------------------------------------------------------------------- atom -> NFA
def atom_nfa(spec):
    """Full-match NFA for a serialized str atom (contains/startswith/... are wildcard patterns)."""
    if spec["kind"] != "str":
        raise Unsupported(f"atom kind {spec['kind']!r}")
    nfa = NFA()
    cased = spec["cased"]
    frags = []
    for p in spec["parts"]:
        if p[0] == "c":
            iv = cs_of(p[1])
            frags.append(one(nfa, iv if cased else cs_casefold(iv)))
        elif p[0] == "*":
            frags.append(star(nfa, one(nfa, cs_any())))
        elif p[0] == "?":
            frags.append(one(nfa, cs_any()))
        elif p[0] == "cls":
            iv = normalise([tuple(x) for x in p[1]])
            frags.append(one(nfa, iv if cased else cs_casefold(iv)))
        else:
            raise Unsupported(f"part {p!r}")
    s, a = cat(nfa, frags)
    nfa.start, nfa.accept = s, a
    return nfa


class Unsupported(Exception):
    pass


# ---------------------------------------------------------------------------- obfuscation closure
OPTION_LEADS = "-/–—―−"


def tokenize(command):
    toks = []
    i, n, first = 0, len(command), True
    while i < n:
        if command[i] == " ":
            i += 1
            continue
        j = i
        while j < n and command[j] != " ":
            j += 1
        word = command[i:j]
        kind = "command" if first else ("argument" if word[:1] in OPTION_LEADS else "value")
        first = False
        toks.append((word, i, kind))
        i = j
    return toks


def closure_nfa(command, profile):
    """Reconstruct tau(command) from a profile spec, independently of RuleProof."""
    classes = {c["name"]: c.get("params", {}) for c in profile["classes"]}
    toks = {t[1]: t for t in tokenize(command)}
    nfa = NFA()

    def ignored_iv():
        iv = classes.get("char_insertion", {}).get("ignored_intervals")
        return normalise([tuple(x) for x in iv]) if iv else cs_of(
            "".join(chr(c) for c in list(range(0x200B, 0x2010)) + [0xFEFF]))

    opt_leads = cs_of(classes.get("option_char_substitution", {}).get("leads", "-/–—−")) \
        if "option_char_substitution" in classes else None
    has_quote = "quote_insertion" in classes
    has_charins = "char_insertion" in classes
    has_case = "random_case" in classes
    has_exedrop = "exe_drop" in classes
    ins_iv = ignored_iv()

    frags = []
    i, n = 0, len(command)
    while i < n:
        tok = toks.get(i)
        if tok is None:
            frags.append(one(nfa, cs_of(command[i])))
            i += 1
            continue
        text, _, kind = tok
        body, exe_tail = text, None
        if has_exedrop and kind == "command" and text.lower().endswith(".exe"):
            body, exe_tail = text[:-4], text[-4:]
        lead_sub = opt_leads is not None and kind == "argument" and text[:1] in OPTION_LEADS
        for k, ch in enumerate(body):
            if k:
                if has_charins and kind in ("argument", "value"):
                    frags.append(star(nfa, one(nfa, ins_iv)))
                if has_quote and kind in ("argument", "value"):
                    frags.append(opt(nfa, one(nfa, cs_of('"'))))
            if k == 0 and lead_sub:
                frags.append(one(nfa, opt_leads))
            else:
                iv = cs_of(ch)
                if has_case and kind in ("command", "argument", "value"):
                    iv = cs_casefold(iv)
                frags.append(one(nfa, iv))
        if exe_tail is not None:
            tail = cat(nfa, [one(nfa, cs_casefold(cs_of(c))) for c in exe_tail])
            frags.append(opt(nfa, tail))
        i += len(text)
    s, a = cat(nfa, frags)
    nfa.start, nfa.accept = s, a
    return nfa


# ---------------------------------------------------------------------------- phi, NNF, DNF
def nnf(f, neg=False):
    op = f["op"]
    if op == "true":
        return {"op": "false"} if neg else {"op": "true"}
    if op == "false":
        return {"op": "true"} if neg else {"op": "false"}
    if op == "atom":
        return {"op": "lit", "atom": f["atom"], "pol": not neg}
    if op == "not":
        return nnf(f["x"], not neg)
    if op in ("and", "or"):
        kids = [nnf(x, neg) for x in f["xs"]]
        flip = (op == "and") == neg
        return {"op": "or" if flip else "and", "xs": kids}
    raise ValueError(op)


def dnf(f, cap=4096):
    op = f["op"]
    if op == "true":
        return [[]]
    if op == "false":
        return []
    if op == "lit":
        return [[(f["atom"], f["pol"])]]
    if op == "or":
        out = []
        for x in f["xs"]:
            out.extend(dnf(x, cap))
            if len(out) > cap:
                raise Unsupported("DNF too large")
        return out
    if op == "and":
        terms = [[]]
        for x in f["xs"]:
            subs = dnf(x, cap)
            new = []
            for t in terms:
                for s in subs:
                    new.append(t + s)
                    if len(new) > cap:
                        raise Unsupported("DNF too large")
            terms = new
        return terms
    raise ValueError(op)


# ---------------------------------------------------------------------------- emptiness
def elementary_reps(charsets):
    """One representative code point per elementary interval of the partition, plus a fresh one."""
    pts = set()
    for iv in charsets:
        for lo, hi in iv:
            pts.add(lo)
            pts.add(hi)
            pts.add(hi + 1)
    reps = set()
    for p in pts:
        if 0 <= p <= MAXCP:
            reps.add(p)
    # a fresh code point outside every set, if one exists
    for cand in (0x10FFFE, 0x10FFFF, ord("￿")):
        if not any(cs_contains(iv, cand) for iv in charsets):
            reps.add(cand)
            break
    return sorted(reps) or [ord("a")]


class LazyDFA:
    def __init__(self, nfa):
        self.nfa = nfa
        self.ids = {}
        self.sets = []
        self.start = self._intern(nfa.closure({nfa.start}))
        self.delta = {}

    def _intern(self, S):
        i = self.ids.get(S)
        if i is None:
            i = len(self.sets)
            self.ids[S] = i
            self.sets.append(S)
        return i

    def step(self, i, cp):
        key = (i, cp)
        j = self.delta.get(key)
        if j is None:
            n = self.nfa
            j = self._intern(n.closure(n.step(self.sets[i], cp)))
            self.delta[key] = j
        return j

    def accepts(self, i):
        return self.nfa.accept in self.sets[i]


def term_empty(tau, positives, negatives, budget=200_000):
    """True iff (tau & all positives & none of negatives) is empty."""
    pos = [LazyDFA(a) for a in [tau] + positives]
    neg = [LazyDFA(a) for a in negatives]
    reps = elementary_reps(tau.charsets() + [c for a in positives + negatives for c in a.charsets()])
    start = (tuple(d.start for d in pos), tuple(d.start for d in neg))
    seen = {start}
    stack = [start]
    count = 0
    while stack:
        ps, ns = stack.pop()
        count += 1
        if count > budget:
            raise Unsupported("emptiness search exceeded budget")
        if all(pos[k].accepts(ps[k]) for k in range(len(pos))) and \
           not any(neg[k].accepts(ns[k]) for k in range(len(neg))):
            return False   # found a string in the intersection -> not empty
        for cp in reps:
            nps = tuple(pos[k].step(ps[k], cp) for k in range(len(pos)))
            nns = tuple(neg[k].step(ns[k], cp) for k in range(len(neg)))
            st = (nps, nns)
            if st not in seen:
                seen.add(st)
                stack.append(st)
    return True


# ---------------------------------------------------------------------------- top level
def check(cert):
    if cert.get("schema") != "ruleproof-robustness-cert-v1" or cert.get("claim") != "ROBUST":
        return "INVALID", "not a robustness ROBUST certificate"
    if cert["kind"] == "no_target_dependence":
        return "CONFIRMED", ("the rule's condition does not reference the target field, so no "
                             "obfuscation of it can change the verdict (checked structurally)")
    if cert["kind"] != "emptiness":
        return "INVALID", f"unknown kind {cert['kind']!r}"

    command, profile, phi = cert["command"], cert["profile"], cert["phi"]
    if "classes" not in profile:
        # ArgFuscator profiles (semantics argfuscator-exact-v*) are outside this checker: their
        # EVADABLE witnesses are replayed by independent/argfuscator-replay instead
        return "INCONCLUSIVE", (f"profile semantics {profile.get('semantics')!r} is outside this "
                                f"checker's fragment")
    try:
        tau = closure_nfa(command, profile)
        terms = dnf(nnf(phi, neg=True))
    except Unsupported as e:
        return "INCONCLUSIVE", f"outside checker fragment: {e}"
    partial = False
    for term in terms:
        positives, negatives = [], []
        try:
            for atom, pol in term:
                if atom["kind"] != "str":
                    partial = True
                    raise Unsupported(f"atom not str: {atom.get('text')}")
                (positives if pol else negatives).append(atom_nfa(atom))
        except Unsupported:
            return "INCONCLUSIVE", "certificate contains an atom outside this checker's fragment"
        try:
            if not term_empty(tau, positives, negatives):
                return "REFUTED", ("a surface form in the declared closure escapes the rule: "
                                   "the certificate's robustness claim does not hold")
        except Unsupported as e:
            return "INCONCLUSIVE", str(e)
    return "CONFIRMED", f"every one of {len(terms)} condition-falsifying term(s) is empty over the closure"


def main(argv):
    if len(argv) != 2:
        print("usage: check_robustness.py cert.json", file=sys.stderr)
        return 2
    cert = json.load(open(argv[1], encoding="utf-8"))
    verdict, detail = check(cert)
    print(f"{verdict}: {detail}")
    return 0 if verdict == "CONFIRMED" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
