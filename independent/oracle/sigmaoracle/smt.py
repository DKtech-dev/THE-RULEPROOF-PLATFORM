"""SMT encoding of rule formulas over the scalar-v1 event model, with Z3 and cvc5 back ends.

Per referenced field f:  pres_f (key present), null_f (value is null), val_f (String).
Per distinct keyword pattern one extra anonymous field (small-model bound, DESIGN.md §keywords).
Every string predicate is `pres ∧ ¬null ∧ val ∈ L` with L an exact regular language over code
points built in ir.py (case-insensitivity by expanding each literal to its case class).

SMT-LIB strings range over code points 0..0x2FFFF.  `cp_check` decides mechanically whether
an UNSAT answer transfers to full Unicode (DESIGN.md §code points).
"""

import time
from fractions import Fraction

from . import charset as CS
from . import ir
from . import numeric
from .casefold import ci_class, fold_cp
from .errors import Unsupported
from .model import (WAtom, NullAtom, ExistsAtom, ReAtom, CidrAtom, NumAtom, atoms_of,
                    fields_of)
from .regexfrag import translate as regex_ir
from .wildcard import DASH_CHARS

SMT_MAX_CP = 0x2FFFF
SURROGATES = ((0xD800, 0xDFFF),)


# ------------------------------------------------------------------ atom languages


def _z3_literal(text):
    """z3 string literal for `text`, character for character.

    z3.StringVal interprets SMT-LIB escapes: StringVal('\\u202e') is ONE character (U+202E),
    so a rule literal spelling a backslash-u sequence was read as a different string. Every
    character outside printable ASCII, and every backslash, is spelled as an explicit \\u{hex}.
    """
    import z3
    return z3.StringVal("".join(c if 0x20 <= ord(c) < 0x7F and c != "\\" else "\\u{%x}" % ord(c)
                                for c in text))

def wildcard_ir(pattern, cased):
    parts = []
    for sym in pattern:
        k = sym[0]
        if k == "lit":
            cp = ord(sym[1])
            cls = (cp,) if cased else ci_class(cp)
            parts.append(ir.lit(sym[1]) if len(cls) == 1 else ir.chars(cls))
        elif k == "any":
            parts.append(ir.ALLCHAR)
        elif k == "star":
            parts.append(ir.SIGMA_STAR)
        elif k == "dash":
            cps = set()
            for d in DASH_CHARS:
                cps.update((ord(d),) if cased else ci_class(ord(d)))
            parts.append(ir.chars(cps))
    return ir.cat(*parts)


def folded_wildcard_ir(pattern):
    """Language of fold(v) for case-insensitive patterns: literals become their fold."""
    parts = []
    for sym in pattern:
        k = sym[0]
        if k == "lit":
            parts.append(ir.lit(chr(fold_cp(ord(sym[1])))))
        elif k == "any":
            parts.append(ir.ALLCHAR)
        elif k == "star":
            parts.append(ir.SIGMA_STAR)
        elif k == "dash":
            parts.append(ir.chars({fold_cp(ord(d)) for d in DASH_CHARS}))
    return ir.cat(*parts)


def folded_tested_cps(pattern):
    out = set()
    for sym in pattern:
        if sym[0] == "lit":
            out.add(fold_cp(ord(sym[1])))
        elif sym[0] == "dash":
            out.update(fold_cp(ord(d)) for d in DASH_CHARS)
    return out


def _fresh_fixed(excluded):
    for x in [ord(c) for c in "zqxj#~"] + list(range(0x4E00, 0x4F00)):
        if fold_cp(x) == x and x not in excluded:
            return x
    raise Unsupported("no fresh fold-fixed character")  # pragma: no cover


def atom_ir(a):
    if isinstance(a, WAtom):
        return wildcard_ir(a.pattern, a.cased)
    if isinstance(a, ReAtom):
        return regex_ir(a.pattern, a.ignorecase, a.dotall)
    if isinstance(a, CidrAtom):
        return numeric.cidr_language(a.network)
    if isinstance(a, NumAtom):
        return numeric.compare_language(a.op, a.bound)
    return None


# ------------------------------------------------------------------ code point check

def cp_check(sets):
    """True iff every membership profile realised by a code point above 0x2FFFF is also
    realised by some code point <= 0x2FFFF (so UNSAT over 0..0x2FFFF transfers)."""
    sets = list(set(sets))
    events = {}
    for sid, s in enumerate(sets):
        for lo, hi in s:
            events.setdefault(lo, []).append((sid, 1))
            events.setdefault(hi + 1, []).append((sid, -1))
    for p in (0, SMT_MAX_CP + 1, CS.MAX_CP + 1):
        events.setdefault(p, [])
    active = {}
    low, high = set(), set()
    positions = sorted(events)
    for i, p in enumerate(positions):
        for sid, d in events[p]:
            active[sid] = active.get(sid, 0) + d
            if active[sid] == 0:
                del active[sid]
        if p > CS.MAX_CP:
            break
        vec = frozenset(active)
        if p <= SMT_MAX_CP:
            low.add(vec)
        else:
            high.add(vec)
    return high <= low


# ------------------------------------------------------------------ back ends

class Z3Backend:
    name = "z3"

    def __init__(self, timeout_ms):
        import z3
        self.z3 = z3
        self.s = z3.Solver()
        self.s.set("timeout", int(timeout_ms))
        self.s.set("random_seed", 0)
        self._re = {}
        self.RS = z3.ReSort(z3.StringSort())

    def version(self):
        return self.z3.get_full_version()

    def bool_var(self, n):
        return self.z3.Bool(n)

    def str_var(self, n):
        return self.z3.String(n)

    def true(self):
        return self.z3.BoolVal(True)

    def false(self):
        return self.z3.BoolVal(False)

    def and_(self, xs):
        xs = list(xs)
        if not xs:
            return self.true()
        return xs[0] if len(xs) == 1 else self.z3.And(*xs)

    def or_(self, xs):
        xs = list(xs)
        if not xs:
            return self.false()
        return xs[0] if len(xs) == 1 else self.z3.Or(*xs)

    def not_(self, x):
        return self.z3.Not(x)

    def implies(self, a, b):
        return self.z3.Implies(a, b)

    def real_var(self, n):
        return self.z3.Real(n)

    def cmp(self, op, x, frac):
        c = self.z3.Q(frac.numerator, frac.denominator)
        return {"lt": x < c, "lte": x <= c, "gt": x > c, "gte": x >= c}[op]

    def in_re(self, s, node):
        return self.z3.InRe(s, self.re(node))

    def re(self, node):
        r = self._re.get(node)
        if r is None:
            r = self._mk(node)
            self._re[node] = r
        return r

    def _mk(self, node):
        z3 = self.z3
        k = node[0]
        if k == "set":
            ivs = CS.clip(node[1], SMT_MAX_CP)
            if not ivs:
                return z3.Empty(self.RS)
            if ivs == ((0, SMT_MAX_CP),):
                return z3.AllChar(self.RS)
            rs = [z3.Range(chr(lo), chr(hi)) for lo, hi in ivs]
            return rs[0] if len(rs) == 1 else z3.Union(*rs)
        if k == "str":
            if any(ord(c) > SMT_MAX_CP for c in node[1]):
                return z3.Empty(self.RS)
            return z3.Re(_z3_literal(node[1]))
        if k == "eps":
            return z3.Re(z3.StringVal(""))
        if k == "none":
            return z3.Empty(self.RS)
        if k == "cat":
            return z3.Concat(*[self.re(x) for x in node[1]])
        if k == "alt":
            return z3.Union(*[self.re(x) for x in node[1]])
        if k == "inter":
            return z3.Intersect(*[self.re(x) for x in node[1]])
        if k == "star":
            return z3.Star(self.re(node[1]))
        if k == "loop":
            return z3.Loop(self.re(node[1]), node[2], node[3])
        if k == "comp":
            return z3.Complement(self.re(node[1]))
        raise ValueError(k)

    def add(self, f):
        self.s.add(f)

    def push(self):
        self.s.push()

    def pop(self):
        self.s.pop()

    def check(self):
        r = self.s.check()
        if r == self.z3.sat:
            self.m = self.s.model()
            return "sat"
        if r == self.z3.unsat:
            return "unsat"
        return "unknown:" + str(self.s.reason_unknown())

    def model_bool(self, v):
        return self.z3.is_true(self.m.eval(v, model_completion=True))

    def model_str(self, v):
        z3 = self.z3
        n = self.m.eval(z3.Length(v), model_completion=True).as_long()
        out = []
        for i in range(n):
            c = self.m.eval(z3.StrToCode(z3.SubString(v, i, 1)), model_completion=True).as_long()
            out.append(chr(c))
        return "".join(out)


class Cvc5Backend:
    name = "cvc5"

    def __init__(self, timeout_ms):
        import cvc5
        from cvc5 import Kind
        self.cvc5 = cvc5
        self.K = Kind
        self.tm = cvc5.TermManager()
        self.s = cvc5.Solver(self.tm)
        self.s.setOption("produce-models", "true")
        self.s.setOption("strings-exp", "true")
        self.s.setOption("incremental", "true")
        self.s.setOption("tlimit-per", str(int(timeout_ms)))
        self.s.setLogic("ALL")
        self._re = {}
        self._vars = {}

    def version(self):
        return "cvc5 " + getattr(self.cvc5, "__version__", "?")

    def _esc(self, s):
        return self.tm.mkString("".join("\\u{%x}" % ord(c) for c in s), True)

    def bool_var(self, n):
        return self.tm.mkConst(self.tm.getBooleanSort(), n)

    def str_var(self, n):
        return self.tm.mkConst(self.tm.getStringSort(), n)

    def true(self):
        return self.tm.mkTrue()

    def false(self):
        return self.tm.mkFalse()

    def and_(self, xs):
        xs = list(xs)
        if not xs:
            return self.true()
        return xs[0] if len(xs) == 1 else self.tm.mkTerm(self.K.AND, *xs)

    def or_(self, xs):
        xs = list(xs)
        if not xs:
            return self.false()
        return xs[0] if len(xs) == 1 else self.tm.mkTerm(self.K.OR, *xs)

    def not_(self, x):
        return self.tm.mkTerm(self.K.NOT, x)

    def implies(self, a, b):
        return self.tm.mkTerm(self.K.IMPLIES, a, b)

    def real_var(self, n):
        return self.tm.mkConst(self.tm.getRealSort(), n)

    def cmp(self, op, x, frac):
        c = self.tm.mkReal(f"{frac.numerator}/{frac.denominator}")
        k = {"lt": self.K.LT, "lte": self.K.LEQ, "gt": self.K.GT, "gte": self.K.GEQ}[op]
        return self.tm.mkTerm(k, x, c)

    def in_re(self, s, node):
        return self.tm.mkTerm(self.K.STRING_IN_REGEXP, s, self.re(node))

    def re(self, node):
        r = self._re.get(node)
        if r is None:
            r = self._mk(node)
            self._re[node] = r
        return r

    def _mk(self, node):
        K, tm = self.K, self.tm
        k = node[0]
        none = lambda: tm.mkTerm(K.REGEXP_NONE)  # noqa: E731
        if k == "set":
            ivs = CS.clip(node[1], SMT_MAX_CP)
            if not ivs:
                return none()
            if ivs == ((0, SMT_MAX_CP),):
                return tm.mkTerm(K.REGEXP_ALLCHAR)
            rs = [tm.mkTerm(K.REGEXP_RANGE, self._esc(chr(lo)), self._esc(chr(hi))) for lo, hi in ivs]
            return rs[0] if len(rs) == 1 else tm.mkTerm(K.REGEXP_UNION, *rs)
        if k == "str":
            if any(ord(c) > SMT_MAX_CP for c in node[1]):
                return none()
            return tm.mkTerm(K.STRING_TO_REGEXP, self._esc(node[1]))
        if k == "eps":
            return tm.mkTerm(K.STRING_TO_REGEXP, tm.mkString(""))
        if k == "none":
            return none()
        if k == "cat":
            return tm.mkTerm(K.REGEXP_CONCAT, *[self.re(x) for x in node[1]])
        if k == "alt":
            return tm.mkTerm(K.REGEXP_UNION, *[self.re(x) for x in node[1]])
        if k == "inter":
            return tm.mkTerm(K.REGEXP_INTER, *[self.re(x) for x in node[1]])
        if k == "star":
            return tm.mkTerm(K.REGEXP_STAR, self.re(node[1]))
        if k == "loop":
            op = tm.mkOp(K.REGEXP_LOOP, node[2], node[3])
            return tm.mkTerm(op, self.re(node[1]))
        if k == "comp":
            return tm.mkTerm(K.REGEXP_COMPLEMENT, self.re(node[1]))
        raise ValueError(k)

    def add(self, f):
        self.s.assertFormula(f)

    def push(self):
        self.s.push()

    def pop(self):
        self.s.pop()

    def check(self):
        r = self.s.checkSat()
        if r.isSat():
            return "sat"
        if r.isUnsat():
            return "unsat"
        return "unknown:" + str(r.getUnknownExplanation())

    def model_bool(self, v):
        return self.s.getValue(v).getBooleanValue()

    def model_str(self, v):
        return self.s.getValue(v).getStringValue()


BACKENDS = {"z3": Z3Backend, "cvc5": Cvc5Backend}


# ------------------------------------------------------------------ the query

def _anon_names(fields, k):
    names, i = [], 0
    taken = set(fields)
    while len(names) < k:
        n = f"__oracle_keyword_field_{i}"
        if n not in taken:
            names.append(n)
        i += 1
    return names


MAX_BRANCHES = 64


def nnf(f, neg=False):
    k = f[0]
    if k == "not":
        return nnf(f[1], not neg)
    if k in ("and", "or"):
        kk = k if not neg else ("or" if k == "and" else "and")
        return (kk, tuple(nnf(g, neg) for g in f[1]))
    if k == "const":
        return ("const", f[1] != neg)
    return ("not", f) if neg else f


def dnf_branches(f):
    """Lazily yield the disjuncts (conjunction tuples) of the DNF of an NNF formula."""
    k = f[0]
    if k == "or":
        for g in f[1]:
            yield from dnf_branches(g)
    elif k == "and":
        def prod(i):
            if i == len(f[1]):
                yield ()
                return
            for left in dnf_branches(f[1][i]):
                for rest in prod(i + 1):
                    yield left + rest
        yield from prod(0)
    else:
        yield (f,)


def solve(formula, engine="z3", timeout_s=5.0, fold_mode=True, branch_phase=True):
    """Decide satisfiability of `formula`.

    Branch phase (exact): the formula is equivalent to the disjunction of its DNF branches.
    Up to MAX_BRANCHES branches are solved separately with a share of the time; a verified
    SAT branch gives `sat`; if the DNF was enumerated completely and every branch is `unsat`,
    the result is `unsat`.  Otherwise the full formula is solved with the remaining time."""
    t0 = time.monotonic()
    if not branch_phase:
        return _solve_one(formula, engine, timeout_s, fold_mode)
    gen = dnf_branches(nnf(formula))
    branches = []
    complete = True
    for b in gen:
        branches.append(b)
        if len(branches) > MAX_BRANCHES:
            complete = False
            break
    if len(branches) <= 1:
        return _solve_one(formula, engine, timeout_s, fold_mode)
    budget_s = 0.6 * timeout_s
    all_unsat = complete
    tried = 0
    for b in branches[:MAX_BRANCHES]:
        spent = time.monotonic() - t0
        if spent >= budget_s:
            all_unsat = False
            break
        per = min(timeout_s / 4, budget_s - spent)
        r = _solve_one(("and", b), engine, per, fold_mode)
        tried += 1
        if r["status"] == "sat":
            r["time_s"] = round(time.monotonic() - t0, 4)
            r["branch_phase"] = {"branches_tried": tried}
            return r
        if r["status"] == "unsupported":
            return r
        if r["status"] != "unsat":
            all_unsat = False
    if all_unsat and tried == len(branches):
        r = {"engine": engine, "status": "unsat", "witness": None, "reasons": [],
             "branch_phase": {"branches_tried": tried, "complete_dnf": True},
             "time_s": round(time.monotonic() - t0, 4)}
        return r
    remaining = max(0.5, timeout_s - (time.monotonic() - t0))
    r = _solve_one(formula, engine, remaining, fold_mode)
    r["time_s"] = round(time.monotonic() - t0, 4)
    r["branch_phase"] = {"branches_tried": tried, "complete_dnf": complete}
    return r


def _solve_one(formula, engine="z3", timeout_s=5.0, fold_mode=True):
    """Decide satisfiability of `formula` over scalar-v1 events.

    Returns dict(status=sat|unsat|unknown|unsupported, witness, reasons, engine, time_s)."""
    from .matcher import match_formula

    t0 = time.monotonic()
    res = {"engine": engine, "status": None, "witness": None, "reasons": []}

    def done(status, **kw):
        res["status"] = status
        res.update(kw)
        res["time_s"] = round(time.monotonic() - t0, 4)
        return res

    atoms = atoms_of(formula)
    try:
        langs = {a: atom_ir(a) for a in atoms}
    except Unsupported as e:
        return done("unsupported", reasons=[e.reason])
    fields = fields_of(atoms)
    kw_atoms = [a for a in atoms if isinstance(a, WAtom) and a.field is None]
    anon = _anon_names(fields, len(kw_atoms))
    num_fields = sorted({a.field for a in atoms if isinstance(a, NumAtom)})
    # Folded mode (DESIGN.md §case folding): a field all of whose value predicates are
    # default case-insensitive wildcard atoms is encoded over w = fold(v).
    raw_fields = {a.field for a in atoms
                  if isinstance(a, (ReAtom, CidrAtom, NumAtom)) or (isinstance(a, WAtom) and a.cased and a.field)}
    folded = set(fields) - raw_fields if fold_mode else set()
    if fold_mode:
        folded |= set(anon)
    flangs = {a: folded_wildcard_ir(a.pattern) for a in atoms if isinstance(a, WAtom) and not a.cased}
    fresh = {}
    for f in folded:
        tested = set()
        for a in atoms:
            if isinstance(a, WAtom) and (a.field == f or a.field is None):
                tested |= folded_tested_cps(a.pattern)
        fresh[f] = _fresh_fixed(tested)

    def lang(a, f):
        return flangs[a] if f in folded else langs[a]
    U = numeric.ambiguous_language() if num_fields else None

    sets = set()
    for a, L in langs.items():
        if L is None:
            continue
        users = (list(fields) + anon) if (isinstance(a, WAtom) and a.field is None) else [a.field]
        if any(u not in folded for u in users):
            ir.charsets(L, sets)
        if any(u in folded for u in users):
            ir.charsets(flangs[a], sets)
    if U is not None:
        ir.charsets(U, sets)
        ir.charsets(numeric.CANON, sets)
    sets.add(CS.ALL)
    cp_ok = cp_check(sets)

    deadline = t0 + timeout_s

    def build(strict_numbers, no_surrogates):
        remaining = max(0.05, deadline - time.monotonic())
        B = BACKENDS[engine](remaining * 1000)
        V = {}
        for f in list(fields) + anon:
            V[f] = (B.bool_var(f"pres|{f}"), B.bool_var(f"null|{f}"), B.str_var(f"val|{f}"))
            B.add(B.implies(V[f][1], V[f][0]))
            if no_surrogates:
                B.add(B.in_re(V[f][2], ir.star(ir.cset(CS.complement(SURROGATES)))))

        def str_ok(f):
            p, n, _ = V[f]
            return B.and_([p, B.not_(n)])

        amb = {}
        cache = {}

        def amb_value(f):
            # One unknown interpretation per ambiguous field value: either "not a number"
            # or a single real number y_f used consistently by every comparison on f.
            if f not in amb:
                amb[f] = (B.bool_var(f"isnum|{f}"), B.real_var(f"num|{f}"))
            return amb[f]

        def enc_atom(a):
            if a in cache:
                return cache[a]
            if isinstance(a, NullAtom):
                t = B.not_(str_ok(a.field))
            elif isinstance(a, ExistsAtom):
                t = V[a.field][0] if a.value else B.not_(V[a.field][0])
            elif isinstance(a, WAtom) and a.field is None:
                t = B.or_([B.and_([str_ok(g), B.in_re(V[g][2], lang(a, g))])
                           for g in list(fields) + anon])
            elif isinstance(a, NumAtom):
                val = V[a.field][2]
                isnum, y = amb_value(a.field)
                t = B.and_([str_ok(a.field),
                            B.or_([B.in_re(val, langs[a]),
                                   B.and_([B.in_re(val, U), isnum,
                                           B.cmp(a.op, y, Fraction(a.bound))])])])
            else:
                t = B.and_([str_ok(a.field), B.in_re(V[a.field][2], lang(a, a.field))])
            cache[a] = t
            return t

        def enc(f):
            k = f[0]
            if k == "atom":
                return enc_atom(f[1])
            if k == "const":
                return B.true() if f[1] else B.false()
            if k == "not":
                return B.not_(enc(f[1]))
            if k == "and":
                # AND: exact regrouping per field, when the field has a positive membership:
                #   AND_i (ok & v in P_i) & AND_j not(ok & v in N_j)
                #     ==  ok & v in (∩_i P_i ∩ ∩_j comp(N_j))
                pos, neg, rest = {}, {}, []
                for g in f[1]:
                    a, sign = None, True
                    if g[0] == "atom":
                        a = g[1]
                    elif g[0] == "not" and g[1][0] == "atom":
                        a, sign = g[1][1], False
                    if isinstance(a, (WAtom, ReAtom, CidrAtom)) and a.field is not None:
                        (pos if sign else neg).setdefault(a.field, []).append((g, lang(a, a.field)))
                    else:
                        rest.append(enc(g))
                terms = rest
                for fld in set(pos) | set(neg):
                    if fld not in pos:
                        #   AND_j not(ok & v in N_j)  ==  not ok  or  v not in U_j N_j
                        Ns = [L for _, L in neg[fld]]
                        terms.append(B.or_([B.not_(str_ok(fld)),
                                            B.not_(B.in_re(V[fld][2], ir.factor_alt(Ns)))]))
                        continue
                    Ls = [L for _, L in pos[fld]] + [ir.comp(L) for _, L in neg.get(fld, [])]
                    terms.append(B.and_([str_ok(fld), B.in_re(V[fld][2], ir.inter(*Ls))]))
                return B.and_(terms)
            # OR: exact regrouping of plain memberships on the same field into one union,
            #   OR_i (ok(f) & v_f in L_i)  ==  ok(f) & v_f in (U_i L_i)
            # and of keyword atoms (each an OR over all fields) into one union per field.
            groups, kw, rest = {}, [], []
            for g in f[1]:
                a = g[1] if g[0] == "atom" else None
                if isinstance(a, (WAtom, ReAtom, CidrAtom)):
                    if a.field is None:
                        kw.append(a)
                    else:
                        groups.setdefault(a.field, []).append(lang(a, a.field))
                else:
                    rest.append(enc(g))
            terms = rest
            for fld, Ls in groups.items():
                terms.append(B.and_([str_ok(fld), B.in_re(V[fld][2], ir.factor_alt(Ls))]))
            if kw:
                terms.extend(B.and_([str_ok(g), B.in_re(V[g][2], ir.factor_alt([lang(a, g) for a in kw]))])
                             for g in list(fields) + anon)
            return B.or_(terms)

        B.add(enc(formula))
        if strict_numbers:
            for f in num_fields:
                B.add(B.not_(B.and_([str_ok(f), B.in_re(V[f][2], U)])))
        return B, V

    def witness(B, V):
        ev = {}
        for f in list(fields) + anon:
            p, n, v = V[f]
            if B.model_bool(p):
                if B.model_bool(n):
                    if f in anon:
                        continue
                    ev[f] = None
                else:
                    w = B.model_str(v)
                    if f in folded:
                        # w is a model of the folded constraints.  A code point x of w with
                        # fold(x) != x fails every (fold-fixed) literal test, exactly like the
                        # fresh fold-fixed code point; replacing it keeps every predicate's
                        # truth, and afterwards fold(w) == w, so v := w realises fold(v) = w.
                        z = chr(fresh[f])
                        w = "".join(c if fold_cp(ord(c)) == ord(c) else z for c in w)
                    ev[f] = w
        return ev

    def attempt(strict, nosur):
        B, V = build(strict, nosur)
        r = B.check()
        if r == "sat":
            return r, witness(B, V), B
        return r, None, B

    try:
        strict = bool(num_fields)
        r, ev, B = attempt(strict, False)
        res["solver_version"] = B.version()
        if r == "sat" and any(0xD800 <= ord(c) <= 0xDFFF for v in ev.values() if v for c in v):
            r, ev, B = attempt(strict, True)
        if r == "sat":
            ok = match_formula(formula, ev)
            if ok is True:
                return done("sat", witness=ev)
            return done("unknown", witness=ev,
                        reasons=[f"witness rejected by the concrete matcher (matcher={ok})"])
        if r == "unsat":
            if strict:
                r2, ev2, _ = attempt(False, False)
                if r2 == "sat":
                    return done("unknown", reasons=["only witnesses use ambiguous number spellings"],
                                witness=ev2)
                if r2 != "unsat":
                    return done("unknown", reasons=[f"solver: {r2}"])
            if not cp_ok:
                return done("unknown", reasons=["UNSAT over code points 0..0x2FFFF does not transfer: "
                                                "some character class is only realised above 0x2FFFF"])
            return done("unsat")
        return done("unknown", reasons=[f"solver: {r}"])
    except Unsupported as e:
        return done("unsupported", reasons=[e.reason])
