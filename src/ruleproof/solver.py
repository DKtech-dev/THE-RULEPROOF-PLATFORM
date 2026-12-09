"""Exact satisfiability with witnesses for formulas over Sigma field atoms.

Search: DPLL-style case splitting over the NNF formula, with *eager* per-field theory checks
(each new literal re-checks only its own field, memoised). Fields are independent variables
(Sigma has no cross-field constraints once fieldref is excluded), so a conjunction of literals
is satisfiable iff every field's literal set is satisfiable -- which `field_theory` decides
exactly over the domain {absent} ∪ strings.

Results are three-valued and the UNSAT answer is only returned when *every* branch was refuted
without any UNKNOWN; budgets and unsupported atoms yield UNKNOWN, never UNSAT.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field as dfield
import math
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from time import monotonic
from typing import Optional

from . import ablation
from .logic import And, Or, nnf
from .product import search as product_search, union_nfa
from .regex import Unsupported
from .semantics import INDEXED_VALUES, SCALAR, require_profile
from .sigma import Atom, atom_nfa, KEYWORD_FIELD

SAT, UNSAT, UNKNOWN = "SAT", "UNSAT", "UNKNOWN"
ABSENT = object()


@dataclass
class Result:
    status: str
    witness: Optional[dict] = None
    reasons: list = dfield(default_factory=list)
    nodes: int = 0

    def __bool__(self):
        return self.status == SAT


class Budget:
    def __init__(self, nodes=200_000, product_states=50_000, *, deadline=None, semantic_profile=SCALAR):
        self.nodes = nodes
        self.product_states = product_states
        self.used = 0
        self.deadline = deadline
        self.semantic_profile = require_profile(semantic_profile)

    def expired(self):
        return self.deadline is not None and monotonic() >= self.deadline


# ----------------------------------------------------------------------------
# single-field theory
# ----------------------------------------------------------------------------
_NUMERIC_TEXT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def _num_value(s):
    text = s.strip(" \t\n\r\f\v")
    return Decimal(text) if _NUMERIC_TEXT.fullmatch(text) else None


def _num_holds(op, bound, value):
    return value is not None and {"lt": value < bound, "lte": value <= bound,
                                  "gt": value > bound, "gte": value >= bound}[op]


def _fmt_num(value: Fraction):
    """Render a terminating rational exactly as a plain decimal (`9.5`, `-0.05`). Bounds and their
    midpoints only use 2 and 5. No exponent: backends and the Sigma specification do not fix the
    numeric reading of `95e-1`, so a witness spelled that way is not portable."""
    places = 0
    numerator, denominator = value.as_integer_ratio()
    while denominator != 1:
        factor = 2 if denominator % 2 == 0 else 5
        numerator *= 10 // factor
        denominator //= factor
        places += 1
    if not places:
        return str(numerator)
    digits = str(abs(numerator)).rjust(places + 1, "0")
    whole, frac = digits[:-places], digits[-places:].rstrip("0")
    return ("-" if numerator < 0 else "") + whole + ("." + frac if frac else "")


_FIELD_CACHE: dict = {}


def field_theory(lits, budget: Budget):
    """Decide a conjunction on one field over absent, explicit null, and strings."""
    if budget.expired():
        return UNKNOWN, None, "timeout"
    key = frozenset(lits)
    if key in _FIELD_CACHE:
        return _FIELD_CACHE[key]
    r = _field_theory(lits, budget)
    if budget.expired():
        return UNKNOWN, None, "timeout"
    if r[0] != UNKNOWN:
        _FIELD_CACHE[key] = r
    return r


def _indexed_field(lits, budget):
    """Each positive predicate needs a value satisfying every negated value predicate."""
    known = [(atom, polarity) for atom, polarity in lits if atom.kind != "unsup"]
    opaque = next((atom for atom, _ in lits if atom.kind == "unsup"), None)
    if all((atom.kind == "null" or (atom.kind == "exists" and atom.payload is False)) == polarity
           for atom, polarity in known):
        return _field_result(ABSENT, opaque)

    positive, negative = [], []
    for atom, polarity in known:
        if atom.kind == "null":
            if polarity:
                return UNSAT, None, None
        elif atom.kind == "exists":
            if atom.payload != polarity:
                return UNSAT, None, None
        elif atom.kind in {"str", "regex", "union", "num"}:
            (positive if polarity else negative).append((atom, polarity))
        else:
            return UNKNOWN, None, f"unsupported indexed value predicate {atom.kind}"

    present = (Atom(None, "null", None, "indexed value"), False)
    required = tuple(negative) + (present,)
    witnesses = {}
    unresolved = None
    for term in positive or [None]:
        constraints = required + (term,) if term else required
        status, witness, reason = field_theory(constraints, budget)
        if status == UNSAT:
            return UNSAT, None, None
        if status == UNKNOWN:
            unresolved = reason
        else:
            witnesses[witness] = None
    if unresolved is not None:
        return UNKNOWN, None, unresolved
    return _field_result(next(iter(witnesses)) if len(witnesses) == 1 else list(witnesses), opaque)


def _field_theory(lits, budget):
    unsupported = next((a for a, _ in lits if a.kind == "unsup"), None)
    known = [(a, pol) for a, pol in lits if a.kind != "unsup"]
    for present, value in ((False, ABSENT), (True, None)):
        if all((a.kind == "null" or (a.kind == "exists" and a.payload == present)) == pol
               for a, pol in known):
            return _field_result(value, unsupported)
    # The remaining alternatives require a non-null text value.
    text_pos, text_neg, nums = [], [], []
    for a, pol in known:
        if a.kind == "null":
            if pol:
                return UNSAT, None, None        # present value cannot be null
        elif a.kind == "exists":
            if a.payload != pol:
                return UNSAT, None, None
        elif a.kind == "num":
            nums.append((a.payload, pol))
        elif a.kind in ("str", "regex", "union"):
            (text_pos if pol else text_neg).append(a)
        else:
            return UNKNOWN, None, f"unsupported: {a.text} (atom kind {a.kind})"
    # A positive member with the same language as an excluded atom adds nothing to the
    # conjunction: L(m) is inside the excluded language, so (U and not N) = (U - {m} and not N).
    excluded = {(a.kind, a.payload) for a in text_neg if a.kind in ("str", "regex")}
    if excluded:
        narrowed = []
        for a in text_pos:
            if a.kind == "union":
                kept = tuple(m for m in a.payload if (m.kind, m.payload) not in excluded)
                if not kept:
                    return UNSAT, None, None
                if len(kept) < len(a.payload):
                    a = kept[0] if len(kept) == 1 else Atom(a.field, "union", kept, a.text)
            elif (a.kind, a.payload) in excluded:
                return UNSAT, None, None
            narrowed.append(a)
        text_pos = narrowed
    current = None
    try:
        neg_str = [a for a in text_neg if a.kind == "str"]
        # Excluded languages are joined by the product anyway; one trie keeps subsets small.
        current = neg_str
        neg = [text_union_nfa(neg_str)] if len(neg_str) > 1 and not ablation.off("trie") else []
        for a in text_neg:
            if a.kind != "str" or len(neg_str) == 1 or ablation.off("trie"):
                current = a
                neg.append(_nfa(a))
        probe = (_member_probe(text_pos, neg, budget) if not nums and not ablation.off("probe")
                 else (UNKNOWN, None))
        pos = []
        if probe[0] != SAT:
            for a in text_pos:
                current = a
                pos.append(_nfa(a))
    except (Unsupported, RecursionError) as e:
        what = current.text if isinstance(current, Atom) else "excluded value list"
        return UNKNOWN, None, f"unsupported: {what} ({e})"
    if nums:
        status, value, reason = _numeric(pos, neg, nums, budget, text_pos)
    elif probe[0] == SAT:
        status, value, reason = SAT, probe[1], None
    else:
        status, witness = product_search(pos, neg, budget.product_states, expired=budget.expired)
        value, reason = (None, witness) if status == UNKNOWN else (witness, None)
    return _field_result(value, unsupported) if status == SAT else (status, value, reason)


def _nfa(a):
    """Full-match automaton of a text atom. A union atom denotes the union of its members."""
    if a.kind == "union":
        return text_union_nfa(a.payload)
    return atom_nfa(a)


_UNION_CACHE: dict = {}


def text_union_nfa(members):
    """One automaton for the union of text atoms.

    Wildcard members become one prefix trie over their compiled parts: concatenation
    distributes over union, so p.A | p.B = p.(A | B) and the trie denotes exactly the union
    of the member languages. Members sharing a leading '*' share one loop state, which keeps
    the subsets of large value lists small. Regular-expression members are joined by union."""
    key = frozenset(members)
    cached = _UNION_CACHE.get(key)
    if cached is not None:
        return cached
    wild = [m for m in members if m.kind == "str"]
    others = [atom_nfa(m) for m in members if m.kind != "str"]
    if ablation.off("trie"):
        others, wild = others + [atom_nfa(m) for m in wild], []
    automata = others + ([_trie_nfa(wild)] if wild else [])
    result = automata[0] if len(automata) == 1 else union_nfa(automata)
    _UNION_CACHE[key] = result
    return result


def _trie_nfa(atoms):
    from .regex import NFA, MAX_NFA_STATES
    from .sigma import parts_to_ast
    root = {}
    end = object()
    for a in sorted(atoms, key=lambda atom: atom.text):
        node = root
        for item in parts_to_ast(*a.payload)[1]:
            node = node.setdefault(item, {})
        node[end] = True
    nfa = NFA()
    start = nfa.new()
    accept = nfa.new()
    nfa.start, nfa.accept = start, accept
    stack = [(start, root)]
    while stack:
        state, node = stack.pop()
        for item, child in node.items():
            if item is end:
                nfa.eps[state].append(accept)
                continue
            if len(nfa.trans) > MAX_NFA_STATES:
                raise Unsupported("automaton too large")
            target = nfa.new()
            if item[0] == "set":
                nfa.trans[state].append((item[1], target))
            else:                       # ('rep', ('set', CharSet), 0, None): a '*' part
                nfa.eps[state].append(target)
                nfa.trans[target].append((item[1][1], target))
            stack.append((target, child))
    return nfa


_TEXT_KINDS = {"str", "regex", "keyword"}


def group_text_disjunctions(f):
    """Merge positive text literals on one field inside a disjunction into one union literal.

    For one field x, (x in L1) or ... or (x in Ln) holds exactly when x is in L1 u ... u Ln, and
    every text atom is false on an absent or null field, as the union is. For keywords,
    (some field in K1) or (some field in K2) holds exactly when some field is in K1 u K2. The
    rewrite is therefore an equivalence over the event model. It removes value-list branching
    from the Boolean search and gives the automaton product one positive language instead of
    one search per alternative."""
    if ablation.off("union"):
        return f
    k = f[0]
    if k == "and":
        return And(*[group_text_disjunctions(x) for x in f[1]])
    if k != "or":
        return f
    kids = [group_text_disjunctions(x) for x in f[1]]
    groups, order = {}, []
    for kid in kids:
        if kid[0] == "lit" and kid[2] and kid[1].kind in _TEXT_KINDS:
            key = kid[1].field
            if key not in groups:
                groups[key] = {}
                order.append(("group", key))
            member = kid[1]
            if member.kind == "keyword":
                member = Atom(KEYWORD_FIELD, "str", member.payload, member.text)
            groups[key].setdefault(member, None)
        else:
            order.append(("kid", kid))
    out = []
    for tag, item in order:
        if tag == "kid":
            out.append(item)
            continue
        members = list(groups[item])
        if len(members) == 1 and members[0].field is not KEYWORD_FIELD:
            out.append(("lit", members[0], True))
        else:
            text = " | ".join(m.text for m in members[:4]) + (" | ..." if len(members) > 4 else "")
            out.append(("lit", Atom(item, "union", tuple(members), text), True))
    return Or(*out)


_PROBE_MEMBERS = 3
_PROBE_STATES = 2_000
_PROBE_MIN_UNION = 64          # smaller unions are cheaper to search exactly than to probe


def _member_probe(text_pos, neg, budget):
    """Look for a witness with each positive union narrowed to one member.

    A member's language is contained in its union, so a witness of the narrowed conjunction
    is a witness of the original one. Only SAT is used from the probe; any other outcome
    falls through to the exact search over the full unions, whose construction can be much
    larger than the probe."""
    unions = [a for a in text_pos if a.kind == "union"]
    if sum(len(u.payload) for u in unions) < _PROBE_MIN_UNION:
        return UNKNOWN, None
    rest = [atom_nfa(a) for a in text_pos if a.kind != "union"]
    for index in range(_PROBE_MEMBERS):
        chosen = [u.payload[min(index, len(u.payload) - 1)] for u in unions]
        status, witness = product_search(rest + [atom_nfa(m) for m in chosen], neg,
                                         min(_PROBE_STATES, budget.product_states), expired=budget.expired)
        if status == SAT:
            return SAT, witness
        if status == UNKNOWN or all(len(u.payload) <= index + 1 for u in unions):
            break
    return UNKNOWN, None


def _field_result(value, unsupported):
    if unsupported is not None:
        return UNKNOWN, None, f"unsupported: {unsupported.text} ({unsupported.payload})"
    return SAT, value, None


def _literal_members(atom):
    """The texts of a literal atom (no wildcard) or of a union of literal atoms, else None."""
    members = atom.payload if atom.kind == "union" else (atom,)
    out = []
    for m in members:
        if m.kind != "str" or any(part[0] != "c" for part in m.payload[0]):
            return None
        out.append(("".join(part[1] for part in m.payload[0]), m))
    return out


_NUMERAL_SEARCH = 400
_NUMERIC_ALPHABET = frozenset("0123456789+-.eE \t\n\r\f\v")


def _spellings(value, extra):
    """Plain-decimal spellings of one value: canonical, then with trailing zeros, then signed.
    Pairwise different under case folding, so each excluded literal rules out at most one."""
    text = _fmt_num(value)
    point = text if "." in text else text + "."
    out = [text] + [point + "0" * i for i in range(1, extra + 1)]
    if not text.startswith("-"):
        out.append("+" + text)
    return out


def _numeric(pos, neg, nums, budget, text_pos=()):
    def num_ok(v):
        return all(_num_holds(op, b, v) == pol for (op, b), pol in nums)

    def text_num_ok(s):
        try:
            return num_ok(_num_value(s))
        except (InvalidOperation, OverflowError, ValueError):
            return False

    # A positive comparison needs a numeral, whose characters all lie in the numeric alphabet;
    # folding never maps into or out of it (see below). A positive wildcard atom with a literal
    # character outside it therefore admits no numeral.
    if any(pol for _, pol in nums):
        for atom in text_pos:
            if atom.kind == "str" and any(part[0] == "c" and part[1] not in _NUMERIC_ALPHABET
                                          for part in atom.payload[0]):
                return UNSAT, None, None
    # Exact case: a positive literal (or list of literals) fixes the numeric reading of every
    # text it admits. Case folding never maps a character into or out of the numeric alphabet
    # (digits, sign, point, e/E, whitespace) except e <-> E, which does not change the value
    # (checked against the Unicode table in tests/test_omega_mixed_numeric.py). So the numeric
    # constraints hold for all of a member's texts or for none: drop the failing members and
    # the remaining question is the exact text search.
    for index, atom in enumerate(text_pos):
        members = _literal_members(atom)
        if members is None:
            continue
        good = [m for text, m in members if text_num_ok(text)]
        if not good:
            return UNSAT, None, None
        narrowed = list(pos)
        if len(good) < len(members):
            narrowed[index] = text_union_nfa(tuple(good)) if len(good) > 1 else atom_nfa(good[0])
        status, witness = product_search(narrowed, neg, budget.product_states, expired=budget.expired)
        if status == SAT and not text_num_ok(witness):   # cannot happen; never return it unchecked
            return UNKNOWN, None, "mixed numeric/string witness failed its numeric check"
        return (status, witness, None) if status != UNKNOWN else (UNKNOWN, None, witness)

    def text_ok(s):
        return all(n.accepts(s) for n in pos) and not any(n.accepts(s) for n in neg)

    nonnumeric_ok = not any(pol for _, pol in nums)
    if nonnumeric_ok and text_ok("x"):
        return SAT, "x", None
    # Conjoining inequalities (including their complements on numeric inputs) yields
    # one interval. At a tied endpoint a strict bound wins.
    lower = upper = None
    reverse = {"gt": "lte", "gte": "lt", "lt": "gte", "lte": "gt"}
    for (op, bound), positive in nums:
        if budget.expired():
            return UNKNOWN, None, "timeout"
        op = op if positive else reverse[op]
        if op in {"gt", "gte"}:
            candidate = (bound, op == "gt")
            lower = candidate if lower is None else max(lower, candidate)
        else:
            candidate = (bound, op == "lte")
            upper = candidate if upper is None else min(upper, candidate)
    empty = lower is not None and upper is not None and (
        lower[0] > upper[0] or (lower[0] == upper[0] and (lower[1] or not upper[1])))
    if empty and not nonnumeric_ok:
        return UNSAT, None, None
    if not empty:
        candidates = []
        if lower is not None and not lower[1]:
            candidates.append(lower[0])
        if upper is not None and upper[1]:
            candidates.append(upper[0])
        if lower is not None and upper is not None:
            candidates.append((lower[0] + upper[0]) / 2)
        elif lower is not None:
            candidates.append(lower[0] + 1)
        else:
            candidates.append(upper[0] - 1)
        for value in candidates:
            if num_ok(value):
                for witness in _spellings(value, len(neg) + 1):
                    if text_ok(witness):
                        return SAT, witness, None
    status, witness = product_search(pos, neg, budget.product_states, expired=budget.expired)
    if status == UNSAT:
        return UNSAT, None, None
    if status == UNKNOWN:
        return UNKNOWN, None, witness
    if text_num_ok(witness):
        return SAT, witness, None
    # Bounded witness search: small numerals of the feasible interval (integers, then one and
    # two decimal places), each in every plain spelling. Only SAT is concluded here.
    if not empty:
        start = lower[0] if lower is not None else (upper[0] - _NUMERAL_SEARCH if upper is not None else 0)
        base = Fraction(math.floor(start))
        for scale, count in ((1, _NUMERAL_SEARCH), (10, _NUMERAL_SEARCH), (100, _NUMERAL_SEARCH)):
            for k in range(count):
                if budget.expired():
                    return UNKNOWN, None, "timeout"
                value = base + Fraction(k, scale)
                if upper is not None and value > upper[0]:
                    break
                if num_ok(value):
                    for text in _spellings(value, 1):
                        if text_ok(text):
                            return SAT, text, None
    return UNKNOWN, None, "mixed numeric/string constraints on one field not decided"


# ----------------------------------------------------------------------------
# boolean search
# ----------------------------------------------------------------------------
class _Search:
    def __init__(self, budget: Budget):
        self.b = budget
        self.decide_field = _indexed_field if budget.semantic_profile == INDEXED_VALUES else field_theory
        self.unknown_reasons = []

    def run(self, todo, lits, values, present=frozenset()):
        """todo: list of NNF formulas (implicit AND). lits: field -> tuple of literals.
        values: field -> current witness value. present: the set of all literals in lits.
        Returns (status, values)."""
        self.b.used += 1
        if self.b.expired():
            self.unknown_reasons.append("timeout")
            return UNKNOWN, None
        if self.b.used > self.b.nodes:
            self.unknown_reasons.append("search budget exhausted")
            return UNKNOWN, None
        todo = list(todo)
        ors = []
        lits = dict(lits)
        values = dict(values)
        present = set(present)
        added = {}
        while todo:
            f = todo.pop()
            k = f[0]
            if k == "true":
                continue
            if k == "false":
                return UNSAT, None
            if k == "and":
                todo.extend(f[1])
                continue
            if k == "or":
                ors.append(f)
                continue
            # literal
            literal = (f[1], f[2])
            if (f[1], not f[2]) in present:
                return UNSAT, None
            if literal in present:
                continue
            present.add(literal)
            added.setdefault(f[1].field, []).append(literal)
        for name, new in added.items():
            lits[name] = lits.get(name, ()) + tuple(new)
        dirty = [name for name in added if name is not KEYWORD_FIELD]
        # Decide each changed field once on its complete conjunction at this node. Checking
        # every intermediate prefix gives the same refutations and repeats the product search.
        for name in dirty:
            st, val, why = self.decide_field(lits[name], self.b)
            if st == UNSAT:
                return UNSAT, None
            if st == UNKNOWN:
                self.unknown_reasons.append(why)
                values.pop(name, None)
            else:
                values[name] = val
        if not ors:
            return self.finish(lits, values)
        # branch on the smallest disjunction first
        ors.sort(key=lambda o: len(o[1]))
        first, rest = ors[0], ors[1:]
        any_unknown = False
        for child in first[1]:
            st, vals = self.run(rest + [child], lits, values, present)
            if st == SAT:
                return SAT, vals
            if st == UNKNOWN:
                any_unknown = True
        return (UNKNOWN, None) if any_unknown else (UNSAT, None)

    def finish(self, lits, values):
        keywords = lits.get(KEYWORD_FIELD, ())
        if not keywords:
            return (SAT, values) if len(values) == len(lits) else (UNKNOWN, None)

        negated, positive = [], []
        pending = any(a.kind == "unsup" for a, _ in keywords)
        for a, pol in keywords:
            if a.kind == "unsup":
                self.unknown_reasons.append(f"unsupported: {a.text} ({a.payload})")
                continue
            # A negative keyword excludes its language on every field. Each positive keyword
            # needs one matching field, and can always use a fresh name in a finite event.
            term = (a, pol) if a.kind == "union" else (Atom(KEYWORD_FIELD, "str", a.payload, a.text), pol)
            (positive if pol else negated).append(term)
        negatives = tuple(negated)
        fresh = (f"_keyword_{i}" for i in range(1, len(lits) + len(positive) + 1))
        checks = [(name, terms + negatives) for name, terms in lits.items() if name is not KEYWORD_FIELD]
        checks += [(next(name for name in fresh if name not in lits), (term,) + negatives) for term in positive]
        for name, terms in checks:
            st, value, reason = self.decide_field(terms, self.b)
            if st == UNSAT:
                return UNSAT, None
            if st == UNKNOWN:
                self.unknown_reasons.append(reason)
                pending = True
            else:
                values[name] = value
        return (UNKNOWN, None) if pending else (SAT, values)


def solve(formula, budget: Optional[Budget] = None) -> Result:
    budget = budget or Budget()
    s = _Search(budget)
    try:
        st, vals = s.run([group_text_disjunctions(nnf(formula))], {}, {})
    except RecursionError:
        return Result(UNKNOWN, reasons=["formula or search exceeds recursion limit"], nodes=budget.used)
    if budget.expired():
        return Result(UNKNOWN, reasons=["timeout"], nodes=budget.used)
    if st == SAT:
        w = {f: v for f, v in vals.items() if v is not ABSENT}
        return Result(SAT, w, [], budget.used)
    reasons = sorted({r for r in s.unknown_reasons if r}) if st == UNKNOWN else []
    return Result(st, None, reasons[:5], budget.used)
