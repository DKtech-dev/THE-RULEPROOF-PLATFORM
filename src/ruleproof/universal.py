"""Universal obfuscation-robustness: every command a rule matches, under a tool's generator.

Research extension (obfuscation-robustness); not part of the submitted system.

:func:`ruleproof.robustness.robustness` asks whether *one* matched command has an obfuscation
the rule misses. Here the question is asked of *all* events the rule matches whose command line
invokes the tool:

    for every event e with R(e), and every x in tau(e.CommandLine):  R(e[CommandLine := x]) ?

Method. The rule's condition is split on its non-command-line atoms: for each truth assignment
``v`` to them that is jointly satisfiable with the rule (decided by RuleProof's solver), the
rule restricted to ``v`` is a Boolean combination of command-line atoms, i.e. a regular
language ``L_v``. The rule is universally robust iff, for every such ``v``,

    tau(L_v) & ~L_v = {}                 (over the commands of L_v that invoke the tool)

``tau`` is ArgFuscator's generator as a rational relation (:mod:`ruleproof.argfuscator_global`),
over-approximated in its token typing (``tau+``). The reduction is mechanised in
``formal/theories/Robust.v`` (``universal_reduction``, ``image_cover``, ``closed_conj``).

Decision, per group of assignments inducing the same formula ``phi`` (a group no matched event
realises is skipped; feasibility is asked of the solver only when needed):

1. split ``phi`` into DNF terms (images distribute over union);
2. a term whose every literal ``l`` is closed, ``tau+(L(l)) <= L(l)``, is robust
   (``tau(A & B) <= tau(A) & tau(B)``);
3. otherwise, look for an evasion on a few concrete members of the term with the exact
   per-command decision (:func:`ruleproof.robustness.robustness`);
4. otherwise, decide ``tau+(L_t) <= L_v`` on the term's joint image.

Hence:

* ROBUST is sound for the exact generator (``tau(L) <= tau+(L)``);
* an EVADABLE verdict is reported only after the counterexample has been re-derived *exactly*:
  an original command ``c`` (by preimage), its membership in the exact per-command closure,
  matcher confirmation on two concrete events, and an independently replayable trace;
* a counterexample that is spurious for the exact generator is refined by checking ``c``
  exactly and excluding it; after a bounded number of refinements the verdict is UNDETERMINED.
"""
from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field
from typing import Optional

from . import logic, matcher, sfa
from . import argfuscator as af
from . import argfuscator_global as ag
from . import robustness as rb
from .solver import atom_nfa, solve, Budget, SAT
from .regex import Unsupported

ROBUST, EVADABLE, UNDETERMINED = "ROBUST", "EVADABLE", "UNDETERMINED"
MAX_REFINEMENTS = 4
DOMAINS = ("all", "trimmed")


def trimmed_commands() -> sfa.SNFA:
    """Non-empty commands with no leading or trailing whitespace (JavaScript's trim set): the
    form in which an operator writes a command. The generator trims its input, so a command
    with surrounding whitespace has outputs that differ from it only by that whitespace; the
    'trimmed' domain sets those normalisation-only differences aside."""
    nt = sfa.cs_minus(sfa.ANY, ag.TRIM)
    return sfa.union(sfa.charset_lang(nt),
                     sfa.concat(sfa.charset_lang(nt), sfa.any_string(), sfa.charset_lang(nt)))


@dataclass
class UniversalResult:
    verdict: str
    rule: str
    tool: str
    profile: int
    valuations: int = 0                     # satisfiable assignments of non-command-line atoms
    reason: Optional[str] = None
    original: Optional[str] = None          # EVADABLE: a command the rule matches ...
    witness: Optional[str] = None           # ... and a generator output of it the rule misses
    event: Optional[dict] = None            # EVADABLE: the matched event (other fields)
    trace: Optional[dict] = None            # EVADABLE: generation trace (replayable)
    refinements: int = 0
    closed_terms: int = 0                   # DNF terms proved robust compositionally
    imaged_terms: int = 0                   # DNF terms proved robust by their joint image
    concrete: bool = False                  # EVADABLE found on a concrete member of a term
    seconds: float = 0.0
    languages: list = field(default_factory=list, repr=False)   # [(assignment, L_v)] if kept


def _ident(a):
    return (a.field, a.kind, a.payload)


def _substitute(f, target, val):
    k = f[0]
    if k in ("true", "false"):
        return f
    if k == "atom":
        a = f[1]
        if a.field == target:
            return f
        return logic.TRUE if val[_ident(a)] else logic.FALSE
    if k == "not":
        return logic.Not(_substitute(f[1], target, val))
    if k == "and":
        return logic.And(*[_substitute(x, target, val) for x in f[1]])
    if k == "or":
        return logic.Or(*[_substitute(x, target, val) for x in f[1]])
    raise ValueError(k)


_LANG = {}


def language(f) -> sfa.SNFA:
    """SNFA of a formula over command-line atoms (via NNF; negated atoms complemented).
    Results are cached by the formula's structure (they are not mutated by callers)."""
    key = repr(f)
    hit = _LANG.get(key)
    if hit is None:
        if len(_LANG) > 4000:
            _LANG.clear()
        hit = _LANG[key] = _language(f)
    return hit


def _language(f) -> sfa.SNFA:
    n = logic.nnf(f)
    cache = {}

    def atom_lang(a, pol):
        key = (_ident(a), pol)
        if key not in cache:
            m = sfa.compact(sfa.from_rp_nfa(atom_nfa(a)))
            if not pol:
                m = sfa.complement(m)
            cache[key] = m
        return cache[key]

    def go(x):
        k = x[0]
        if k == "true":
            return sfa.any_string()
        if k == "false":
            return sfa.empty_lang()
        if k == "lit":
            return atom_lang(x[1], x[2])
        if k == "and":
            out = go(x[1][0])
            for y in x[1][1:]:
                out = sfa.compact(sfa.intersect(out, go(y)))
            return out
        if k == "or":
            return sfa.compact(sfa.union(*[go(y) for y in x[1]]))
        raise ValueError(k)
    return sfa.compact(go(n))


MAX_TERMS = 256


def term_literals(f, max_terms=MAX_TERMS):
    """DNF terms of f (a formula over command-line atoms) as lists of (atom, polarity), or
    None when the DNF has more than ``max_terms`` terms."""
    n = logic.nnf(f)

    def dnf(x):
        k = x[0]
        if k == "true":
            return [[]]
        if k == "false":
            return []
        if k == "lit":
            return [[(x[1], x[2])]]
        if k == "or":
            out = []
            for y in x[1]:
                out.extend(dnf(y))
                if len(out) > max_terms:
                    raise OverflowError
            return out
        if k == "and":
            out = [[]]
            for y in x[1]:
                out = [a + b for a in out for b in dnf(y)]
                if len(out) > max_terms:
                    raise OverflowError
            return out
        raise ValueError(k)
    try:
        return dnf(n)
    except OverflowError:
        return None


def literal_formula(lit):
    a, pol = lit
    return ("atom", a) if pol else logic.Not(("atom", a))


def term_formula(term):
    return logic.And(*[literal_formula(l) for l in term]) if term else logic.TRUE


def term_languages(f, max_terms=MAX_TERMS) -> list:
    """Languages of the DNF terms of f, whose union is L(f); [L(f)] when the DNF has more
    than ``max_terms`` terms. Images distribute over union, so tau(L(f)) <= M iff
    tau(L_i) <= M for every term."""
    terms = term_literals(f, max_terms)
    if terms is None:
        return [language(f)]
    out = []
    for t in terms:
        m = language(term_formula(t))
        if m.final:
            out.append(m)
    return out


_CLOSED = {}


def literal_closed(G, lit, max_states=400_000) -> bool:
    """tau+(L(lit)) <= L(lit) (over the commands that invoke the tool): the literal is closed
    under the generator. A conjunction of closed literals is closed, since
    tau(A & B) <= tau(A) & tau(B). False also when the check is inconclusive."""
    key = (id(G), _ident(lit[0]), lit[1])
    hit = _CLOSED.get(key)
    if hit is None:
        # Only the local over-approximation: the literal's whole-language image is the most
        # expensive object of the analysis (every command containing the literal), and when
        # the local check fails the term is decided anyway -- on concrete members first, then
        # by the term's joint image, a smaller language.
        try:
            L = language(literal_formula(lit))
            hit = local_included(G.profile, L, L)
        except MemoryError:
            hit = False
        _CLOSED[key] = hit
    return hit


_IMAGES = {}
LOCAL_MAX_PAIRS = 20_000          # the local check is a shortcut: give up early
LOCAL_MAX_STATES = 60_000          # per stage: the local check is an optional shortcut


def local_included(profile, L, M) -> bool:
    """tau_loc(L) <= M for the profile's local over-approximation of the generator
    (argfuscator_global.LocalModel, which contains tau): a sufficient condition for
    tau+(L) <= M. False when it fails or is inconclusive (the exact check then decides)."""
    try:
        img = ag.LocalModel.of(profile).image(L, max_states=LOCAL_MAX_STATES)
        ok, _ = sfa.included(img, M, max_pairs=LOCAL_MAX_PAIRS)
        return ok is True
    except MemoryError:
        return False


def literal_image(G, lit):
    """tau+(L(lit)), cached per model and literal (bounded cache)."""
    key = (id(G), _ident(lit[0]), lit[1])
    hit = _IMAGES.get(key)
    if hit is None:
        if len(_IMAGES) >= 48:
            _IMAGES.pop(next(iter(_IMAGES)))
        hit = _IMAGES[key] = G.image(language(literal_formula(lit)))
    return hit


CONCRETE_SAMPLES = 12


def free_atoms(rule, target=rb.DEFAULT_TARGET) -> dict:
    """The rule's atoms on fields other than the target, by identity."""
    free = {}
    for a in logic.atoms(rule.formula):
        if a.field != target:
            free.setdefault(_ident(a), a)
    return free


_UNSET = object()


class Group:
    """Assignments of the non-target atoms that induce the same formula ``phi`` over target
    atoms, as partial assignments (cubes: an atom a cube leaves out does not occur in the
    formula once the others are fixed). Whether any of them is satisfiable together with the
    rule (and an example event) is decided lazily, only when a counterexample needs an event."""

    def __init__(self, phi, free):
        self.phi, self.free, self.vals = phi, free, []
        self._ev = _UNSET

    def _cube(self, val):
        return [("atom", self.free[k]) if b else logic.Not(("atom", self.free[k]))
                for k, b in val.items()]

    def event(self, rule, budget_ms=4000):
        """An event satisfying the rule under one of the assignments ({} if the solver gives
        no concrete event), None if no assignment is satisfiable, or "unknown"."""
        if self._ev is _UNSET:
            ev, unknown = None, False
            if len(self.vals) > CUBES_PER_CALL:
                # one call for the whole group: the rule and the disjunction of its cubes
                res = solve(logic.And(rule.formula, logic.Or(*[logic.And(*self._cube(v))
                                                              for v in self.vals])),
                            Budget(deadline=time.monotonic() + budget_ms / 1000.0))
                if res.status == SAT:
                    ev = res.witness if isinstance(res.witness, dict) else {}
                elif res.status != "UNSAT":
                    unknown = True
                self._ev = "unknown" if (ev is None and unknown) else ev
                if self._ev != "unknown":
                    return self._ev
                ev, unknown = None, False
            for val in self.vals:
                res = solve(logic.And(rule.formula, *self._cube(val)),
                            Budget(deadline=time.monotonic() + budget_ms / 1000.0))
                if res.status == SAT:
                    ev = res.witness if isinstance(res.witness, dict) else {}
                    break
                if res.status != "UNSAT":
                    unknown = True
            self._ev = "unknown" if (ev is None and unknown) else ev
        return self._ev


CUBES_PER_CALL = 8
MAX_GROUPS = 4096


def _subst_atom(f, ident, val):
    """f with the atoms of identity ``ident`` replaced by the constant ``val``."""
    k = f[0]
    if k in ("true", "false"):
        return f
    if k == "atom":
        return (logic.TRUE if val else logic.FALSE) if _ident(f[1]) == ident else f
    if k == "not":
        return logic.Not(_subst_atom(f[1], ident, val))
    if k == "and":
        return logic.And(*[_subst_atom(x, ident, val) for x in f[1]])
    if k == "or":
        return logic.Or(*[_subst_atom(x, ident, val) for x in f[1]])
    raise ValueError(k)


def _next_free(fs, target):
    for f in fs:
        for a in logic.atoms(f):
            if a.field != target:
                return _ident(a)
    return None


def phi_groups(rule, target=rb.DEFAULT_TARGET, extra=()) -> list:
    """Group the assignments of the non-target atoms by the formula they induce over target
    atoms (and over the target atoms of each formula in ``extra``, e.g. a hardened rule).

    Shannon expansion: branch on a non-target atom that still occurs, substitute, simplify, and
    stop when none occurs; each leaf is a cube (a partial assignment) and its formula. This
    yields the same groups as enumerating all 2^n assignments, without enumerating them: the
    atoms a cube leaves out do not occur in its formula, so every completion induces it."""
    free = free_atoms(rule, target)
    for f in extra:
        for a in logic.atoms(f):
            if a.field != target:
                free.setdefault(_ident(a), a)
    groups = {}
    stack = [((rule.formula,) + tuple(extra), {})]
    while stack:
        fs, cube = stack.pop()
        if fs[0] == logic.FALSE:
            continue
        k = _next_free(fs, target)
        if k is None:
            key = repr(fs)
            g = groups.get(key)
            if g is None:
                if len(groups) >= MAX_GROUPS:
                    raise rb._Abstain(f"more than {MAX_GROUPS} distinct command-line formulas "
                                      f"over {len(free)} non-command-line atoms")
                g = groups[key] = Group(fs[0], free)
                g.others = fs[1:]
            g.vals.append(cube)
            continue
        for b in (False, True):                  # True explored first
            stack.append((tuple(_subst_atom(f, k, b) for f in fs), {**cube, k: b}))
    return list(groups.values())


def valuations(rule, target=rb.DEFAULT_TARGET, budget_ms=4000):
    """[(assignment, formula over target atoms, example event)] for every assignment of the
    non-target atoms that is satisfiable together with the rule (eager; see phi_groups)."""
    free = free_atoms(rule, target)
    out = []
    for g in phi_groups(rule, target):
        for val in g.vals:
            single = Group(g.phi, free)
            single.vals = [val]
            ev = single.event(rule, budget_ms)
            if ev == "unknown":
                raise rb._Abstain("solver inconclusive on an assignment")
            if ev is not None:
                out.append((val, g.phi, ev))
    return out


def universal_robustness(rule, profile: af.ToolProfile, tool: str, *, target=rb.DEFAULT_TARGET,
                         max_states=400_000, keep_languages=False, domain="all"):
    """``domain`` restricts the original commands: "all" (every string) or "trimmed"
    (:func:`trimmed_commands`). The rule's matching after obfuscation is always checked on the
    unrestricted language."""
    if domain not in DOMAINS:
        raise ValueError(domain)
    t0 = time.time()
    res = UniversalResult(UNDETERMINED, rule.title or "", tool, profile.index)
    try:
        G = ag.GlobalModel.of(profile, tool)
        groups = phi_groups(rule, target)
    except rb._Abstain as e:
        res.reason = e.reason
        return _done(res, t0)
    except (Unsupported, af.OutOfDomain) as e:
        res.reason = str(e)
        return _done(res, t0)
    res.valuations = len(groups)
    for g in groups:
        phi = g.phi
        Lv = None                                # L_v is built only if some term needs it
        terms = term_literals(phi)
        if terms is None:
            terms = [None]                       # too many terms: the whole language at once
        for term in terms:
            try:
                if term is not None and all(literal_closed(G, l) for l in term):
                    res.closed_terms += 1
                    continue
                if Lv is None:
                    Lv = language(phi)
                    if keep_languages:
                        res.languages.append((g.vals[0], Lv))
            except Unsupported as e:
                res.reason = f"a command-line atom is not regular: {e}"
                return _done(res, t0)
            if not Lv.final:
                break
            Lt = language(term_formula(term)) if term is not None else Lv
            if not Lt.final:
                continue
            ev = g.event(rule)
            if ev is None:
                break                            # no event realises this group: vacuous
            if ev == "unknown":
                res.reason = "solver inconclusive on the feasibility of an assignment"
                return _done(res, t0)
            r = _concrete(res, rule, profile, Lt, ev, target, domain)
            if r is None:
                try:
                    r = _check_term(res, rule, profile, G, Lv, Lt, ev, target, domain)
                except MemoryError:
                    res.reason = "state explosion in the whole-language image (memory limit)"
                    r = res
            if r is not None:
                return _done(r, t0)
            res.imaged_terms += 1
    res.verdict = ROBUST
    return _done(res, t0)


def _concrete(res, rule, profile, Lt, ev, target, domain):
    """Look for an evasion among a few concrete members of the term, by the exact
    per-command decision; res completed as EVADABLE, or None."""
    if ev is None:
        return None
    L = Lt if domain == "all" else sfa.intersect(Lt, trimmed_commands())
    # canonical invocations "tool ..." of the term, shortest first, each one excluded in turn
    L = sfa.compact(sfa.intersect(L, sfa.concat(sfa.literal(profile.tool + " "), sfa.any_string())))
    samples = []
    for prefer in ("xaZ09_-. ", " ab-/:=.\\", "a "):
        for _ in range(CONCRETE_SAMPLES // 3):
            w = sfa.shortest_word(L, prefer)
            if w is None:
                break
            samples.append(w)
            L = sfa.compact(sfa.difference(L, sfa.literal(w)))
    for c in samples:
        event = dict(ev)
        event[target] = c
        try:
            if matcher.evaluate(rule.doc, event) is not True:
                continue
            r = rb.robustness(rule, event, profile, target_field=target)
        except Exception:
            continue
        if r.verdict == rb.EVADABLE:
            res.verdict, res.original, res.witness = EVADABLE, c, r.witness
            res.event = {k: v for k, v in event.items() if k != target}
            res.trace = profile.explain(c, r.witness)
            res.concrete = True
            return res
    return None


def _check_term(res, rule, profile, G, Lv, Lt, ev, target, domain):
    """None if tau+(Lt) <= Lv (this term is robust); otherwise res, completed as EVADABLE or
    UNDETERMINED."""
    L = Lt if domain == "all" else sfa.compact(sfa.intersect(Lt, trimmed_commands()))
    if local_included(profile, L, Lv):
        return None                         # the local over-approximation already proves it
    mf = "over"
    attempt = 0
    while attempt <= MAX_REFINEMENTS:
        langs = G.chain(L, multi_flip=mf)
        ok, x = sfa.included(langs[-1], Lv)
        if ok is True:
            break
        if ok is None:
            res.reason = f"emptiness check inconclusive: {x}"
            return res
        c = G.preimage(L, langs, x)
        if c is None and mf == "over":
            # the counterexample may come from the multi-character flip gadget: redo this
            # assignment with exact multi-character flips
            mf = "exact"
            continue
        if c is None or ev is None:
            res.reason = "could not reconstruct an original command"
            return res
        verdict = _confirm(rule, profile, ev, target, c, x)
        if verdict is not None:
            event, x2, trace = verdict
            res.verdict, res.original, res.witness = EVADABLE, c, x2
            res.event = {k: v for k, v in event.items() if k != target}
            res.trace = trace
            res.refinements = attempt
            return res
        # spurious for the exact generator: exclude this original and retry
        L = sfa.compact(sfa.difference(L, sfa.literal(c)))
        attempt += 1
        res.refinements = attempt
    else:
        res.reason = f"{MAX_REFINEMENTS} spurious counterexamples (typing over-approximation)"
        return res
    return None


def _confirm(rule, profile, ev, target, c, x):
    """Exact confirmation of a counterexample: (event, witness, trace) or None."""
    event = dict(ev)
    event[target] = c
    try:
        if matcher.evaluate(rule.doc, event) is not True:
            return None
        produced = profile.generates(c, x)      # exact membership, no closure built
    except (af.OutOfDomain, Exception):
        return None
    if produced:
        e2 = dict(event)
        e2[target] = x
        if matcher.evaluate(rule.doc, e2) is False:
            return event, x, profile.explain(c, x)
    # x not produced by the exact generator from c: decide c exactly instead
    r = rb.robustness(rule, event, profile, target_field=target)
    if r.verdict == rb.EVADABLE:
        return event, r.witness, profile.explain(c, r.witness)
    return None


def _done(res, t0):
    res.seconds = round(time.time() - t0, 2)
    return res
