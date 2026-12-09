#!/usr/bin/env python3
"""Second, independent checker for RuleProof `ruleproof-refutation-v2` certificates.

    check2.py CERT.json RULE.yml [RULE.yml] [--claim C] [--timeout S] [--lenient]

It imports nothing from RuleProof. Rule semantics come from the independent oracle
(`independent/oracle/sigmaoracle`: its own YAML loader and typing, condition parser, modifier
expansion, Unicode folding and SMT encodings), and the proof is checked as follows:

1. Atoms. Atom i is the i-th distinct detection map item, enumerated over the rules in order,
   their detection identifiers in document order (`condition` excluded) and the items of each
   search in order. Two items are the same atom when the oracle builds the same formula for
   them after folding the literals of case-insensitive wildcard atoms with the oracle's fold. The certificate's atom count must equal this count. (RuleProof numbers atoms by its own
   expansion; if the two numberings differ, this checker rejects: incompleteness, never
   unsoundness, because every check below uses this checker's own atoms.)
2. Splits. A node [i, f, t] assigns atom i false in f and true in t; i must be unassigned.
3. Leaf 0. The claim must hold under strong-Kleene evaluation of the oracle's condition trees
   for every completion of the partial assignment (unsat: A is false; subsumes: A false or B
   true; equivalent: A and B both decided and equal).
4. Leaf ["empty", F]. The conjunction of the assigned atoms on field F (each as the oracle's
   formula or its negation) must be UNSAT. Default: every engine (z3 and cvc5) answers unsat.
   With --lenient: at least one unsat and none sat.

Soundness: the tree covers every assignment of its split atoms; every path ends in a leaf that
either fixes the claim for all completions or has no realizing event (fields are independent
in an event, so an unrealizable assignment on one field has no event). Hence no event violates
the claim, under the oracle's semantics, which is the point of a second checker.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import unicodedata

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "oracle"))

from sigmaoracle.casefold import fold_str  # noqa: E402
from sigmaoracle.condition import parse_condition  # noqa: E402
from sigmaoracle.decide import solve_formula  # noqa: E402
from sigmaoracle.errors import Unsupported  # noqa: E402
from sigmaoracle.model import WAtom, mk_and, mk_not  # noqa: E402
from sigmaoracle.rule import _field_item  # noqa: E402
from sigmaoracle.yamlload import load_yaml_text  # noqa: E402

SCHEMA = "ruleproof-refutation-v2"
CLAIMS = {"unsat": 1, "subsumes": 2, "equivalent": 2}
MAX_NODES = 100_000


class Reject(Exception):
    pass


def _kleene(values, target):
    """Strong Kleene and/or: target=True for or, False for and."""
    unknown = False
    for v in values:
        if v is target:
            return target
        if v is None:
            unknown = True
    return None if unknown else (not target)


def _identity(f):
    """Atom identity: the oracle formula with the literals of case-insensitive wildcard atoms
    folded by the oracle's own fold. Folded-equal patterns match exactly the same texts under
    the oracle's semantics, so merging them is exact (RuleProof numbers atoms this way too)."""
    if isinstance(f, WAtom) and not f.cased:
        return WAtom(f.field, tuple(("lit", fold_str(t[1])) if t[0] == "lit" else t for t in f.pattern), False)
    if isinstance(f, tuple):
        return tuple(_identity(x) for x in f)
    return f


class Atoms:
    def __init__(self):
        self.formulas, self.fields, self.index = [], [], {}

    def add(self, key, value):
        try:
            f = _field_item(key, value)
        except Unsupported as e:
            raise Reject(f"item outside the oracle's domain: {key}: {e}")
        field = key.split("|")[0]
        if not field:
            raise Reject("field-less item")
        key = _identity(f)
        if key not in self.index:
            self.index[key] = len(self.formulas)
            self.formulas.append(f)
            self.fields.append(field)
        return self.index[key]


def _search(sel, atoms):
    if isinstance(sel, dict) and sel:
        return ("and", [("atom", atoms.add(k, v)) for k, v in sel.items()])
    if isinstance(sel, list) and sel and all(isinstance(x, dict) and x for x in sel):
        return ("or", [_search(x, atoms) for x in sel])
    raise Reject("searches must be non-empty field maps or lists of them")


def _rule(doc, atoms):
    if not isinstance(doc, dict) or "correlation" in doc or "filter" in doc:
        raise Reject("not a plain rule document")
    det = doc.get("detection")
    if not isinstance(det, dict) or "timeframe" in det or "condition" not in det:
        raise Reject("detection outside the fragment")
    ids = [k for k in det if k != "condition"]
    if any(not isinstance(k, str) for k in ids):
        raise Reject("non-string identifier")
    searches = {k: _search(det[k], atoms) for k in ids}
    conds = det["condition"] if isinstance(det["condition"], list) else [det["condition"]]
    if not conds or any(not isinstance(c, str) for c in conds):
        raise Reject("condition must be a string or list of strings")
    try:
        trees = [parse_condition(c, ids) for c in conds]
    except Unsupported as e:
        raise Reject(f"condition outside the oracle's domain: {e}")
    return ("or", [("cond", t) for t in trees]), searches


def _eval(rule, assignment):
    top, searches = rule

    def s(node):
        if node[0] == "atom":
            return assignment.get(node[1])
        return _kleene((s(x) for x in node[1]), node[0] == "or")

    def c(ast):
        k = ast[0]
        if k == "id":
            return s(searches[ast[1]])
        if k == "not":
            v = c(ast[1])
            return None if v is None else not v
        if k in ("and", "or"):
            return _kleene((c(x) for x in ast[1]), k == "or")
        raise Reject(f"condition node {k!r}")

    return _kleene((c(t[1]) for t in top[1]), True)


def _closed(rules, claim, assignment):
    left = _eval(rules[0], assignment)
    if claim == "unsat":
        return left is False
    if claim == "subsumes" and left is False:
        return True
    right = _eval(rules[1], assignment)
    if claim == "subsumes":
        return right is True
    return left is not None and left == right


def _scope(doc):
    ls = doc.get("logsource", {})
    if not isinstance(ls, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in ls.items()):
        raise Reject("invalid logsource")
    return {k: v for k, v in ls.items() if k != "definition"}


def check(cert, paths, claim=None, timeout=10.0, lenient=False):
    """Return a report dict; raise Reject with the reason on any failure."""
    if not isinstance(cert, dict) or cert.get("schema") != SCHEMA:
        raise Reject("not a v2 certificate")
    c = cert.get("claim")
    if c not in CLAIMS or (claim is not None and claim != c) or len(paths) != CLAIMS[c]:
        raise Reject("claim / rule count mismatch")
    if cert.get("semantic_profile") != "scalar-v1":
        raise Reject("the oracle implements scalar-v1 only")
    raw = [open(p, "rb").read() for p in paths]
    if cert.get("rule_sha256") != [hashlib.sha256(b).hexdigest() for b in raw]:
        raise Reject("rule digest mismatch")
    try:
        docs = [load_yaml_text(b.decode("utf-8")) for b in raw]
    except Unsupported as e:
        raise Reject(f"YAML outside the oracle's domain: {e}")
    if len(docs) == 2 and _scope(docs[0]) != _scope(docs[1]):
        raise Reject("different logsource scopes")
    for d in docs:
        _scope(d)
    atoms = Atoms()
    rules = [_rule(d, atoms) for d in docs]
    if cert.get("atoms") != len(atoms.formulas):
        raise Reject(f"atom count {cert.get('atoms')} differs from this checker's {len(atoms.formulas)}")
    stats = {"nodes": 0, "closed_leaves": 0, "empty_leaves": 0, "smt_calls": 0,
             "empty_all_engines": 0, "empty_one_engine": 0, "empty_unconfirmed": 0}
    cache = {}
    assignment = {}

    def empty(field):
        lits = tuple(sorted((i, t) for i, t in assignment.items() if atoms.fields[i] == field))
        if lits not in cache:
            if not lits:
                cache[lits] = (False, "no assigned atom on the field")
            else:
                f = mk_and([atoms.formulas[i] if t else mk_not(atoms.formulas[i]) for i, t in lits])
                r = solve_formula(f, ("z3", "cvc5"), timeout)
                stats["smt_calls"] += 1
                per = {e: x["status"] for e, x in r["per_engine"].items()}
                every = all(s == "unsat" for s in per.values())
                some = "unsat" in per.values() and "sat" not in per.values()
                stats["empty_all_engines" if every else "empty_one_engine" if some else "empty_unconfirmed"] += 1
                cache[lits] = (every if not lenient else some, per)
        return cache[lits]

    def walk(node):
        stats["nodes"] += 1
        if stats["nodes"] > MAX_NODES:
            raise Reject("node budget")
        if type(node) is int and node == 0:
            if not _closed(rules, c, assignment):
                raise Reject("leaf does not close")
            stats["closed_leaves"] += 1
            return
        if isinstance(node, list) and len(node) == 2 and node[0] == "empty" and isinstance(node[1], str):
            ok, info = empty(node[1])
            if not ok:
                raise Reject(f"empty leaf on {node[1]!r} not confirmed: {info}")
            stats["empty_leaves"] += 1
            return
        if (not isinstance(node, list) or len(node) != 3 or type(node[0]) is not int
                or not 0 <= node[0] < len(atoms.formulas) or node[0] in assignment):
            raise Reject("invalid split")
        for truth, child in zip((False, True), node[1:]):
            assignment[node[0]] = truth
            walk(child)
        del assignment[node[0]]

    walk(cert.get("proof"))
    stats.update(claim=c, atoms=len(atoms.formulas), unicode_checker=unicodedata.unidata_version,
                 unicode_certificate=cert.get("unicode_version"))
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("certificate")
    ap.add_argument("rules", nargs="+")
    ap.add_argument("--claim")
    ap.add_argument("--timeout", type=float, default=10.0)
    ap.add_argument("--lenient", action="store_true")
    a = ap.parse_args()
    try:
        rep = check(json.load(open(a.certificate)), a.rules, a.claim, a.timeout, a.lenient)
    except Reject as e:
        print(json.dumps({"accepted": False, "reason": str(e)}))
        sys.exit(3)
    print(json.dumps({"accepted": True, **rep}))


if __name__ == "__main__":
    main()
