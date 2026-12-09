"""Least repair (rho) -> regular expression, for deployment as `CommandLine|re` (E7, risk R31).

A saved least repair (exp_certify --save-least) is a class NFA H_v: its edge labels are sets of
character classes, and the class table maps code-point intervals to classes. The regex is built
in four steps:
1. determinise over class symbols (subset construction), with a state cap;
2. minimise (Moore partition refinement) and drop dead states;
3. turn each edge's class set into a character set (the union of the classes' intervals);
4. state elimination on the generalised NFA. The next state removed is the one with the
   smallest (in-degree x out-degree), and the regex length is capped.

Results that exceed a cap are reported as TOO_LARGE with the stage and size reached. They are
never truncated or approximated. Validation is by sampling (`validate`): accepted words drawn
from the DFA, uniformly random words and one-character mutations, each compared between
`re.fullmatch` and `SavedRepair.accepts`. That is evidence, not proof of equivalence.

The regex is case-sensitive, like Sigma `|re` without flags. It is anchored with `\\A` and `\\Z`
for Python `re` (the E7 engine); `portable` gives `^(?:...)$` instead. In most engines `$` also
matches before a final newline, a difference that `portable` users must take into account.
"""
from __future__ import annotations

import random
import re
import sys
from collections import defaultdict

MAX_DFA = 200_000
MAX_REGEX = 2_000_000


class TooLarge(Exception):
    pass


def class_intervals(rep):
    """{class id: [(lo, hi)]} from a SavedRepair's class table."""
    out = defaultdict(list)
    for lo, k in zip(rep._lo, rep._cls):
        out[k].append(lo)
    # each class's intervals: rebuild from the sorted lo list (hi = next lo - 1)
    ivs = defaultdict(list)
    los = rep._lo
    for i, lo in enumerate(los):
        hi = (los[i + 1] - 1) if i + 1 < len(los) else 0x10FFFF
        ivs[rep._cls[i]].append((lo, hi))
    return dict(ivs)


def determinise(rep, nclasses):
    start = frozenset(rep._close(rep.init))
    index, trans, fin, todo = {start: 0}, [], [], [start]
    while todo:
        S = todo.pop()
        i = index[S]
        while len(trans) <= i:
            trans.append({})
            fin.append(False)
        fin[i] = bool(S & rep.fin)
        by = defaultdict(set)
        for q in S:
            for ivs, q2 in rep.lab.get(q, ()):
                for lo, hi in ivs:
                    for c in range(lo, hi + 1):
                        by[c].add(q2)
        for c, T in by.items():
            T = frozenset(rep._close(T))
            if T not in index:
                if len(index) >= MAX_DFA:
                    raise TooLarge(f"dfa>{MAX_DFA}")
                index[T] = len(index)
                todo.append(T)
            trans[i][c] = index[T]
    while len(trans) < len(index):
        trans.append({})
        fin.append(False)
    for S, i in index.items():
        fin[i] = bool(S & rep.fin)
    return trans, fin


def minimise(trans, fin):
    n = len(trans)
    # drop states that cannot reach a final state
    rev = defaultdict(set)
    for p, t in enumerate(trans):
        for q in t.values():
            rev[q].add(p)
    live, stack = {q for q in range(n) if fin[q]}, [q for q in range(n) if fin[q]]
    while stack:
        q = stack.pop()
        for p in rev[q]:
            if p not in live:
                live.add(p)
                stack.append(p)
    block = {q: int(fin[q]) for q in live}
    while True:
        sig = {}
        new = {}
        for q in live:
            s = (block[q], tuple(sorted((c, block[t]) for c, t in trans[q].items() if t in live)))
            new[q] = sig.setdefault(s, len(sig))
        if len(sig) == len(set(block.values())):
            break
        block = new
    ren = {b: i for i, b in enumerate(sorted(set(block.values())))}
    block = {q: ren[b] for q, b in block.items()}
    m = len(ren)
    mt = [dict() for _ in range(m)]
    mf = [False] * m
    for q in live:
        b = block[q]
        mf[b] = fin[q]
        for c, t in trans[q].items():
            if t in live:
                mt[b][c] = block[t]
    start = block.get(0)
    return mt, mf, start


def _esc(cp):
    ch = chr(cp)
    if ch.isalnum() and cp < 128:
        return ch
    if cp < 0x10000:
        return f"\\u{cp:04x}"
    return f"\\U{cp:08x}"


def charset(classes, civs):
    ivs = sorted(iv for c in classes for iv in civs[c])
    merged = []
    for lo, hi in ivs:
        if merged and lo <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    if len(merged) == 1 and merged[0][0] == merged[0][1]:
        return _esc(merged[0][0])
    body = "".join(_esc(lo) if lo == hi else f"{_esc(lo)}-{_esc(hi)}" for lo, hi in merged)
    return f"[{body}]"


def _alt(a, b):
    if a is None:
        return b
    if b is None or a == b:
        return a
    return f"{a}|{b}"


def _grp(r):
    """Parenthesise unless r is a single atom (a char, a set or already one group)."""
    if len(r) <= 1 or re.fullmatch(r"\\u[0-9a-f]{4}|\\U[0-9a-f]{8}|\[[^\[\]]*\]", r):
        return r
    return f"(?:{r})"


def _cat(*parts):
    out = []
    for p in parts:
        if p == "":
            continue
        out.append(_grp(p) if "|" in p else p)
    return "".join(out)


def eliminate(mt, mf, start, civs):
    if start is None:
        return None                                    # empty language
    n = len(mt)
    S, F = n, n + 1
    E = defaultdict(dict)                              # E[p][q] = regex
    for p, t in enumerate(mt):
        by = defaultdict(list)
        for c, q in t.items():
            by[q].append(c)
        for q, cs in by.items():
            E[p][q] = charset(cs, civs)
    E[S][start] = ""
    for q in range(n):
        if mf[q]:
            E[q][F] = _alt(E[q].get(F), "")
    return _eliminate_gnfa(E, n, S, F)


def _eliminate_gnfa(E, n, S, F):
    pred = defaultdict(set)
    for p in list(E):
        for q in E[p]:
            pred[q].add(p)
    alive = set(range(n))
    total = sum(len(r) for p in E for r in E[p].values())
    while alive:
        k = min(alive, key=lambda s: (len(pred[s] - {s})) * (len(E[s]) - (s in E[s])))
        alive.discard(k)
        loop = E[k].pop(k, None)
        star = f"{_grp(loop)}*" if loop else ""
        pred[k].discard(k)
        outs = list(E[k].items())
        for p in list(pred[k]):
            a = E[p].pop(k)
            for q, b in outs:
                r = _cat(a, star, b)
                old = E[p].get(q)
                E[p][q] = _alt(old, r)
                total += len(E[p][q]) - (len(old) if old is not None else 0)
                pred[q].add(p)
        for q, _ in outs:
            pred[q].discard(k)
        del E[k]
        if total > MAX_REGEX:
            raise TooLarge(f"regex>{MAX_REGEX} with {len(alive)} states left")
    return E[S].get(F)


def nfa_eps_free(rep):
    """The class NFA without epsilon edges, trimmed to useful states, as (trans, fin, start)
    in the shape `eliminate` takes, except that trans[p] maps a target to a class set and
    there may be several initial states (merged through a fresh start state)."""
    states = set(rep.init) | set(rep.fin) | set(rep.lab) | set(rep.eps)
    for q in list(rep.lab):
        states |= {q2 for _, q2 in rep.lab[q]}
    E = defaultdict(lambda: defaultdict(set))
    fin = set()
    for p in states:
        cl = rep._close({p})
        if cl & rep.fin:
            fin.add(p)
        for q in cl:
            for ivs, q2 in rep.lab.get(q, ()):
                for lo, hi in ivs:
                    E[p][q2].update(range(lo, hi + 1))
    init = set(rep.init)
    fwd, stack = set(init), list(init)
    while stack:
        p = stack.pop()
        for q in E[p]:
            if q not in fwd:
                fwd.add(q)
                stack.append(q)
    rev = defaultdict(set)
    for p in fwd:
        for q in E[p]:
            rev[q].add(p)
    useful, stack = fin & fwd, list(fin & fwd)
    while stack:
        q = stack.pop()
        for p in rev[q]:
            if p not in useful:
                useful.add(p)
                stack.append(p)
    ids = {q: i for i, q in enumerate(sorted(useful))}
    trans = [dict() for _ in ids]
    for p in useful:
        for q, cs in E[p].items():
            if q in useful:
                trans[ids[p]][ids[q]] = cs
    return trans, [q in fin for q in sorted(useful)], [ids[q] for q in init if q in useful]


def eliminate_nfa(trans, fin, starts, civs):
    """State elimination on an epsilon-free class NFA (several initial states allowed)."""
    if not starts:
        return None
    # reuse `eliminate` by giving it per-target class sets as single pseudo-classes:
    n = len(trans)
    S, F = n, n + 1
    E = defaultdict(dict)
    for p, t in enumerate(trans):
        for q, cs in t.items():
            E[p][q] = charset(cs, civs)
    for s0 in starts:
        E[S][s0] = _alt(E[S].get(s0), "")
    for q in range(n):
        if fin[q]:
            E[q][F] = _alt(E[q].get(F), "")
    return _eliminate_gnfa(E, n, S, F)


def to_regex(rep, dfa_cap=20_000):
    """Returns (regex or None for the empty language, stats). Raises TooLarge.
    Tries the minimal DFA first (often much smaller); if determinisation exceeds `dfa_cap`
    states, eliminates states on the epsilon-free class NFA (the registered E7 method)."""
    global MAX_DFA
    civs = class_intervals(rep)
    old, MAX_DFA = MAX_DFA, dfa_cap
    try:
        trans, fin = determinise(rep, len(civs))
        mt, mf, start = minimise(trans, fin)
        r = eliminate(mt, mf, start, civs)
        return r, {"path": "min-dfa", "dfa_states": len(trans), "min_states": len(mt),
                   "classes": len(civs), "regex_chars": None if r is None else len(r)}
    except TooLarge as e:
        if not str(e).startswith("dfa>"):
            raise
    finally:
        MAX_DFA = old
    trans, fin, starts = nfa_eps_free(rep)
    try:
        r = eliminate_nfa(trans, fin, starts, civs)
    except TooLarge as e:
        raise TooLarge(f"{e} (nfa path, {len(trans)} useful epsilon-free states)")
    return r, {"path": "nfa", "nfa_states": len(trans), "classes": len(civs),
               "regex_chars": None if r is None else len(r)}


def python_pattern(r):
    return r"\A(?:" + r + r")\Z"


def portable(r):
    return "^(?:" + r + ")$"


def validate(rep, r, n=300, seed=0, maxlen=60):
    """Sampling check of re.fullmatch(r) against rep.accepts. Returns (checked, mismatches)."""
    rx = re.compile(python_pattern(r)) if r is not None else None
    rng = random.Random(seed)
    civs = class_intervals(rep)
    trans, fin, starts = nfa_eps_free(rep)
    words = []
    for _ in range(n if starts else 0):                # walks through the epsilon-free NFA
        q, w = rng.choice(starts), []
        for _ in range(rng.randint(0, maxlen)):
            if not trans[q]:
                break
            q, cs = rng.choice(list(trans[q].items()))
            c = rng.choice(sorted(cs))
            lo, hi = rng.choice(civs[c])
            w.append(chr(rng.randint(lo, min(hi, 0xFFFF)) if lo <= 0xFFFF else lo))
        words.append("".join(w))
    pool = [chr(cp) for c in civs for lo, hi in civs[c][:2] for cp in (lo, min(hi, 0xFFFF))
            if cp <= 0xFFFF and not 0xD800 <= cp <= 0xDFFF]
    for _ in range(n):                                 # random words
        words.append("".join(rng.choice(pool) for _ in range(rng.randint(0, maxlen))))
    for w in list(words[:n]):                          # one-character mutations
        if w:
            i = rng.randrange(len(w))
            words.append(w[:i] + rng.choice(pool) + w[i + 1:])
    bad = []
    for w in words:
        a = rep.accepts(w)
        b = bool(rx.fullmatch(w)) if rx is not None else False
        if a != b:
            bad.append(w)
    return len(words), bad


if __name__ == "__main__":
    import gzip
    import json
    import pickle
    import time
    sys.path.insert(0, __file__.rsplit("/", 1)[0])
    import least_match as lm
    for fn in sys.argv[1:]:
        rep = lm.SavedRepair(pickle.load(gzip.open(fn)))
        t0 = time.time()
        try:
            r, st = to_regex(rep)
            chk, bad = validate(rep, r)
            st.update(checked=chk, mismatches=len(bad))
        except TooLarge as e:
            st = {"too_large": str(e)}
        st.update(outcome=rep.outcome, tool=rep.tool, profile=rep.profile, group=rep.group)
        st.update(file=fn.rsplit("/", 1)[1], seconds=round(time.time() - t0, 1))
        print(json.dumps(st), flush=True)
