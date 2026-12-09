"""Second, solver-free decision procedure for the wildcard fragment.

Fragment: atoms are wildcard matches (literals, `*`, `?`; cased or default case-insensitive;
field or keyword), `null`, `exists`; arbitrary Boolean structure.  Anything else (regex,
cidr, numeric, windash dash classes) -> unsupported.

Method (DESIGN.md §enumerator, small-model theorem):
  * per field, the alphabet is one representative per "letter-test profile" of the literal
    symbols on that field, plus one fresh code point that fails every literal test;
  * strings are explored breadth-first up to the length bound
        n = P + (P + 1) * t,   P = sum of non-star symbols over the field's patterns,
                               t = 1 + longest run of consecutive `?` in those patterns,
    with de-duplication of NFA configurations (two prefixes with identical configuration
    vectors have identical futures, so this is still exhaustive);
  * field vectors are combined by exhaustive product and the formula is evaluated.
Budgets are explicit; exceeding one yields `unsupported` (kind budget), never a verdict.
"""

import itertools
import time

from .casefold import fold_cp, ci_class
from .errors import Unsupported, budget
from .model import WAtom, NullAtom, ExistsAtom, atoms_of, evaluate
from . import wildcard as W

STEP_BUDGET = 2_000_000  # NFA symbol-steps (configurations x letters x patterns)
TIME_BUDGET_S = 30.0
_ABSENT = object()
PRODUCT_BUDGET = 2_000_000


def _closure(p, states):
    out = set(states)
    stack = list(states)
    while stack:
        i = stack.pop()
        if i < len(p) and p[i][0] == "star" and i + 1 not in out:
            out.add(i + 1)
            stack.append(i + 1)
    return frozenset(out)


def _step(p, cased, states, x):
    nxt = set()
    fx = fold_cp(x)
    for i in states:
        if i >= len(p):
            continue
        k = p[i][0]
        if k == "star":
            nxt.add(i)
        elif k == "any":
            nxt.add(i + 1)
        else:  # lit
            c = ord(p[i][1])
            if (x == c) if cased else (fx == fold_cp(c)):
                nxt.add(i + 1)
    return _closure(p, nxt)


def _fresh(tests):
    def ok(x):
        return all(not ((x == c) if cased else (fold_cp(x) == fold_cp(c))) for c, cased in tests)
    for x in [ord(ch) for ch in "zq#~0Z!"] + list(range(0x4E00, 0x4F00)):
        if ok(x):
            return x
    raise budget("no fresh character found")  # pragma: no cover


def alphabet(patterns):
    """One representative per letter-test profile, plus a fresh character (returned first)."""
    tests = sorted({(ord(s[1]), cased) for p, cased in patterns for s in p if s[0] == "lit"})
    fresh = _fresh(tests)
    cands = {c for c, _ in tests}
    for c, cased in tests:
        if not cased:
            cands.update(ci_class(c))
    reps = {}

    def profile(x):
        return tuple((x == c) if cased else (fold_cp(x) == fold_cp(c)) for c, cased in tests)

    reps[profile(fresh)] = fresh
    for x in sorted(cands):
        reps.setdefault(profile(x), x)
    return [fresh] + [x for x in reps.values() if x != fresh]


def length_bound(patterns):
    P = sum(W.fixed_count(p) for p, _ in patterns)
    t = 1 + max([W.max_any_run(p) for p, _ in patterns] + [0])
    return P + (P + 1) * t


def string_vectors(patterns, counter):
    """Map: acceptance vector (tuple of bools, one per pattern) -> a shortest witness string."""
    if not patterns:
        return {(): ""}
    A = alphabet(patterns)
    n = length_bound(patterns)
    start = tuple(_closure(p, {0}) for p, _ in patterns)
    seen = {start: ""}
    frontier = [start]
    for _level in range(n):
        if not frontier:
            break
        new = []
        for conf in frontier:
            s = seen[conf]
            for x in A:
                counter[0] += len(patterns)
                if counter[0] > STEP_BUDGET:
                    raise budget("enumerator step budget exceeded")
                if time.monotonic() > counter[1]:
                    raise budget("enumerator time budget exceeded")
                c2 = tuple(_step(p, cased, st, x) for (p, cased), st in zip(patterns, conf))
                if c2 not in seen:
                    seen[c2] = s + chr(x)
                    new.append(c2)
        frontier = new
    vecs = {}
    for conf, s in seen.items():
        v = tuple(len(p) in st for (p, _), st in zip(patterns, conf))
        if v not in vecs or len(s) < len(vecs[v]):
            vecs[v] = s
    return vecs


def check_fragment(atoms):
    for a in atoms:
        if isinstance(a, WAtom):
            if any(s[0] == "dash" for s in a.pattern):
                raise Unsupported("enumerator: windash classes are outside the wildcard fragment")
        elif not isinstance(a, (NullAtom, ExistsAtom)):
            raise Unsupported(f"enumerator: {type(a).__name__} outside the wildcard fragment")


def enum_solve(formula):
    from .matcher import match_formula
    t0 = time.monotonic()
    res = {"engine": "enum", "status": None, "witness": None, "reasons": []}

    def done(status, **kw):
        res["status"] = status
        res.update(kw)
        res["time_s"] = round(time.monotonic() - t0, 4)
        return res

    atoms = atoms_of(formula)
    try:
        check_fragment(atoms)
        kws = [a for a in atoms if isinstance(a, WAtom) and a.field is None]
        fields = sorted({a.field for a in atoms if getattr(a, "field", None) is not None})
        counter = [0, t0 + TIME_BUDGET_S]
        # per field: list of options (own_values: dict atom->bool, kwvec, value)
        options = []
        for f in fields:
            own_w = [a for a in atoms if isinstance(a, WAtom) and a.field == f]
            own_o = [a for a in atoms if isinstance(a, (NullAtom, ExistsAtom)) and a.field == f]
            pats = [(a.pattern, a.cased) for a in own_w] + [(a.pattern, a.cased) for a in kws]
            vecs = string_vectors(pats, counter)
            opts = []
            for state in ("absent", "null"):
                vals = {a: False for a in own_w}
                for a in own_o:
                    if isinstance(a, NullAtom):
                        vals[a] = True
                    else:
                        vals[a] = (state == "null") == a.value
                opts.append((vals, (False,) * len(kws), None if state == "null" else _ABSENT))
            for vec, s in vecs.items():
                vals = dict(zip(own_w, vec[:len(own_w)]))
                for a in own_o:
                    vals[a] = False if isinstance(a, NullAtom) else a.value
                opts.append((vals, tuple(vec[len(own_w):]), s))
            options.append(opts)
        # anonymous fields: OR-closure of up to len(kws) keyword vectors
        anon = {(False,) * len(kws): []}
        if kws:
            kv = string_vectors([(a.pattern, a.cased) for a in kws], counter)
            for _ in range(len(kws)):
                new = dict(anon)
                for vec, strs in anon.items():
                    for v2, s2 in kv.items():
                        u = tuple(x or y for x, y in zip(vec, v2))
                        if u not in new:
                            new[u] = strs + [s2]
                anon = new
        total = len(anon)
        for o in options:
            total *= len(o)
        if total > PRODUCT_BUDGET:
            raise budget(f"enumerator product budget exceeded ({total})")
        for combo in itertools.product(*options):
            for avec, astrs in anon.items():
                vals = {}
                kwv = list(avec)
                for (own, kvec, _), _f in zip(combo, fields):
                    vals.update(own)
                    kwv = [x or y for x, y in zip(kwv, kvec)]
                for a, b in zip(kws, kwv):
                    vals[a] = b
                if evaluate(formula, vals.__getitem__):
                    ev = {}
                    for (own, kvec, s), f in zip(combo, fields):
                        if s is _ABSENT:
                            continue
                        ev[f] = s
                    i = 0
                    for s in astrs:
                        while f"__oracle_keyword_field_{i}" in ev:
                            i += 1
                        ev[f"__oracle_keyword_field_{i}"] = s
                        i += 1
                    ok = match_formula(formula, ev)
                    if ok is True:
                        return done("sat", witness=ev, steps=counter[0])
                    return done("unknown", witness=ev,
                                reasons=[f"enumerator witness rejected by matcher ({ok})"])
        return done("unsat", steps=counter[0])
    except Unsupported as e:
        return done("unsupported", reasons=[e.reason], kind=e.kind)
