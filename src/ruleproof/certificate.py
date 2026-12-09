"""Independent refutation checker for scalar literal, presence and Boolean rules.

A proof is a tree of field partition splits and closed leaves. The verifier
derives each partition and checks the supplied tree without importing the
symbolic compiler, automata or decision engine, except for the safe YAML reader.
"""
from __future__ import annotations

from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import ipaddress
from itertools import combinations
import json
import re
from pathlib import Path
from time import monotonic
from unicodedata import unidata_version

import yaml

from . import matcher
from .semantics import INDEXED_VALUES, SCALAR, require_profile
from .sigma import MAX_RULE_BYTES, load_yaml_docs

CLAIMS = ("unsat", "subsumes", "equivalent")
SCHEMA = "ruleproof-literal-refutation-v1"
MAX_BYTES = 2_000_000
MAX_NODES = 100_000
MAX_FIELDS = 32
MAX_LITERALS = 256
MAX_LITERAL_LENGTH = 4096
MAX_INDEXED_CLASSES = 8
DEFAULT_VERIFY_SECONDS = 60.0
_MISSING = object()
_OTHER = object()


class CertificateError(ValueError):
    """An unsupported query or a rejected certificate."""


def _scope(doc):
    """Logsource without `definition`, which is analyst documentation in the Sigma
    specification and never selects events (kept separate from the compiler on purpose)."""
    logsource = doc.get("logsource", {})
    if not isinstance(logsource, dict):
        return logsource
    return {key: value for key, value in logsource.items() if key != "definition"}


def _read(path, limit):
    with Path(path).open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise CertificateError("certificate or rule exceeds its byte limit")
    return data


def _read_rule(path):
    data = _read(path, MAX_RULE_BYTES)
    try:
        docs = load_yaml_docs(data.decode("utf-8"))
    except (yaml.YAMLError, ValueError, RecursionError) as exc:
        raise CertificateError("invalid certificate rule input") from exc
    if len(docs) != 1 or type(docs[0]) is not dict:
        raise CertificateError("each certificate input must contain exactly one rule mapping")
    if "action" in docs[0]:
        raise CertificateError("collection documents (action) are outside the certificate fragment")
    return sha256(data).hexdigest(), docs[0]


def _literal(value, cased):
    if not isinstance(value, str) or len(value) > MAX_LITERAL_LENGTH:
        raise CertificateError("certificate requires bounded string literals")
    tokens = matcher._tokens_of(value)
    if any(not isinstance(token, str) for token in tokens):
        raise CertificateError("wildcards are outside the certificate fragment")
    text = "".join(tokens)
    return text if cased else matcher._fold(text)


def _search(selection, fields, modes):
    if isinstance(selection, list) and selection and all(isinstance(item, dict) for item in selection):
        return ("or", [_search(item, fields, modes) for item in selection])
    if not isinstance(selection, dict) or not selection:
        raise CertificateError("certificate requires nonempty named field maps")
    items = []
    for key, values in selection.items():
        if not isinstance(key, str):
            raise CertificateError("invalid certificate field")
        field, *mods = key.split("|")
        if any(part != part.strip().lower() for part in mods):
            raise CertificateError("modifier outside the certificate fragment")
        flags = set(mods)
        if not field or len(flags) != len(mods) or flags - {"all", "cased", "exists"}:
            raise CertificateError("modifier outside the certificate fragment")
        if field not in fields and len(fields) >= MAX_FIELDS:
            raise CertificateError("certificate field limit exceeded")
        literals = fields.setdefault(field, set())
        choices = values if isinstance(values, list) else [values]
        if not choices or ("all" in flags and not isinstance(values, list)) or len(choices) > MAX_LITERALS:
            raise CertificateError("invalid certificate value list")
        predicates = []
        for value in choices:
            if "exists" in flags:
                if "cased" in flags or type(value) is not bool:
                    raise CertificateError("certificate exists requires a Boolean")
                predicates.append(("exists", field, value))
            elif value is None and "cased" not in flags:
                predicates.append(("null", field, None))
            else:
                cased = "cased" in flags
                if modes.setdefault(field, cased) != cased:
                    raise CertificateError("mixed casing on one field is outside the certificate fragment")
                literal = _literal(value, cased)
                literals.add(literal)
                if sum(map(len, fields.values())) > MAX_LITERALS:
                    raise CertificateError("certificate literal limit exceeded")
                predicates.append(("literal", field, literal))
        items.append(("and" if "all" in flags else "or", predicates))
    return ("and", items)


def _parse(doc, fields, modes):
    if "correlation" in doc or "filter" in doc:
        raise CertificateError("correlation and external filters are outside the certificate fragment")
    det = doc.get("detection")
    if (not isinstance(det, dict) or "timeframe" in det or
            any(not isinstance(key, str) or not re.fullmatch(r"[^\s|]+", key) for key in det)):
        raise CertificateError("invalid certificate detection mapping")
    logsource = doc.get("logsource", {})
    if not isinstance(logsource, dict) or any(not isinstance(k, str) or not isinstance(v, str)
                                             for k, v in logsource.items()):
        raise CertificateError("invalid certificate logsource")
    conditions = det.get("condition")
    conditions = conditions if isinstance(conditions, list) else [conditions]
    if not conditions:
        raise CertificateError("empty certificate condition")
    try:
        selectors = [matcher._parse_cond(condition, det) for condition in conditions]
    except (matcher.Undecided, ValueError, IndexError, RecursionError) as exc:
        raise CertificateError(f"condition outside the certificate fragment ({exc})") from exc
    searches = {name: _search(value, fields, modes) for name, value in det.items() if name != "condition"}
    return ("or", selectors), searches


def _query(paths, claim, semantic_profile):
    require_profile(semantic_profile)
    if claim not in CLAIMS or len(paths) != (1 if claim == "unsat" else 2):
        raise CertificateError("claim and rule count do not agree")
    if len(paths) not in (1, 2):
        raise CertificateError("invalid certificate rule count")
    digests, docs = zip(*map(_read_rule, paths))
    if len(docs) == 2 and _scope(docs[0]) != _scope(docs[1]):
        raise CertificateError("certificate comparison requires equal logsource scopes")
    fields, modes = {}, {}
    parsed = [_parse(doc, fields, modes) for doc in docs]
    partitions = {}
    for field, literals in sorted(fields.items()):
        classes = (*sorted(literals), _OTHER)
        if semantic_profile == INDEXED_VALUES:
            if len(classes) > MAX_INDEXED_CLASSES:
                raise CertificateError("indexed certificate allows at most eight element classes per field")
            partitions[field] = tuple(subset for size in range(len(classes) + 1)
                                      for subset in combinations(classes, size))
        else:
            partitions[field] = (_MISSING, None, *classes)
    header = {"schema": SCHEMA, "claim": claim, "semantic_profile": semantic_profile,
              "rule_sha256": list(digests), "unicode_version": unidata_version}
    return header, parsed, partitions


def _matches(query, assignment):
    condition, searches = query

    def predicate(tree):
        kind = tree[0]
        if kind in {"and", "or"}:
            return matcher._decide((predicate(child) for child in tree[1]), target=kind == "or")
        _, field, expected = tree
        if field not in assignment:
            return None
        value = assignment[field]
        if isinstance(value, tuple):
            if kind == "exists":
                return bool(value) == expected
            if kind == "null":
                return not value
            return expected in value
        if kind == "exists":
            return (value is not _MISSING) == expected
        if kind == "null":
            return value is _MISSING or value is None
        return value == expected

    return matcher._eval_tree(condition, lambda name: predicate(searches[name]))


def _closed(query, claim, assignment):
    left = _matches(query[0], assignment)
    if claim == "unsat":
        return left is False
    if claim == "subsumes" and left is False:
        return True
    right = _matches(query[1], assignment)
    if claim == "subsumes":
        return right is True
    return left is not None and left == right


_FRAGMENT_ERRORS = ("outside the certificate fragment", "bounded string literals")


def certify(paths, claim, *, semantic_profile=SCALAR, max_nodes=MAX_NODES):
    """Produce a literal-partition proof when the rules allow it, else an item proof (v2)."""
    try:
        return certify_v1(paths, claim, semantic_profile=semantic_profile, max_nodes=max_nodes)
    except CertificateError as exc:
        if not any(text in str(exc) for text in _FRAGMENT_ERRORS):
            raise
    return certify_v2(paths, claim, semantic_profile=semantic_profile, max_nodes=max_nodes)


def certify_v1(paths, claim, *, semantic_profile=SCALAR, max_nodes=MAX_NODES):
    """Produce a tree proving the requested claim or raise CertificateError."""
    header, query, partitions = _query(paths, claim, semantic_profile)
    fields = tuple(partitions)
    remaining = min(max_nodes, MAX_NODES)
    assignment = {}

    def prove(index):
        nonlocal remaining
        remaining -= 1
        if remaining < 0:
            raise CertificateError("certificate node budget exhausted")
        if _closed(query, claim, assignment):
            return 0
        if index == len(fields):
            raise CertificateError("claim has a counterexample in the literal partition")
        field = fields[index]
        children = []
        for value in partitions[field]:
            assignment[field] = value
            children.append(prove(index + 1))
        del assignment[field]
        return [field, children]

    return dict(header, proof=prove(0))


def _same(a, b):
    """Equality that also requires equal JSON types (2.0 is not 2, true is not 1)."""
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def _header_matches(certificate, header):
    return (certificate.keys() == header.keys() | {"proof"}
            and all(_same(certificate[k], v) for k, v in header.items()))


def verify(certificate, paths, *, semantic_profile=SCALAR, claim=None, max_seconds=DEFAULT_VERIFY_SECONDS):
    """Verify every split and closed leaf, returning the exact checked claim header.

    The check has its own node, state, work and time budgets, so it terminates without relying
    on signals; any budget overrun is a rejection (CertificateError)."""
    if isinstance(certificate, dict) and certificate.get("schema") == SCHEMA_V2:
        return verify_v2(certificate, paths, semantic_profile=semantic_profile, claim=claim, max_seconds=max_seconds)
    if not isinstance(certificate, dict):
        raise CertificateError("expected a certificate object")
    if claim is not None and claim != certificate.get("claim"):
        raise CertificateError("certificate claim differs from the requested claim")
    header, query, partitions = _query(paths, certificate.get("claim"), semantic_profile)
    if not _header_matches(certificate, header):
        raise CertificateError("certificate header, semantic profile or rule digest mismatch")
    assignment = {}
    remaining = MAX_NODES
    budget = _budget(max_seconds)

    def check(node):
        nonlocal remaining
        remaining -= 1
        if remaining < 0:
            raise CertificateError("certificate node budget exhausted")
        if remaining % 256 == 0:
            _check_deadline(budget)
        if type(node) is int and node == 0:
            if not _closed(query, header["claim"], assignment):
                raise CertificateError("proof leaf does not close")
            return
        if not isinstance(node, list) or len(node) != 2:
            raise CertificateError("invalid proof split")
        field, children = node
        if (not isinstance(field, str) or field not in partitions or field in assignment or
                not isinstance(children, list) or len(children) != len(partitions[field])):
            raise CertificateError("proof split does not cover its field partition")
        for value, child in zip(partitions[field], children):
            assignment[field] = value
            check(child)
        del assignment[field]

    check(certificate["proof"])
    return header


def _unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise CertificateError("duplicate certificate key")
    return result


def _reject_constant(value):
    raise ValueError(f"non-standard JSON constant {value}")


def load_certificate(path):
    try:
        data = _read(path, MAX_BYTES).decode("utf-8")
        return json.loads(data, object_pairs_hook=_unique_keys, parse_constant=_reject_constant)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise CertificateError(f"invalid certificate JSON: {exc}") from exc


def serialize(certificate):
    payload = json.dumps(certificate, ensure_ascii=True, separators=(",", ":"))
    if len(payload) > MAX_BYTES:
        raise CertificateError("certificate exceeds its byte limit")
    return payload


# ---------------------------------------------------------------------------
# Schema v2: item decisions with independently checked wildcard emptiness
# ---------------------------------------------------------------------------
# A v2 proof is a binary tree over atoms, where an atom is one detection map item
# ("Image|endswith: [a, b]" is one atom). A node is 0 (the claim closes under the partial
# atom assignment in three-valued logic), ["empty", field] (the assigned atoms on that field
# are jointly unrealizable) or [atom, false_child, true_child]. The checker re-derives every
# "empty" leaf with its own position-set automata for wildcard patterns, over an alphabet of
# the pattern characters plus one character that occurs in none of them. Pattern semantics
# (modifier expansion, escaping, case folding) come from the independent matcher.

SCHEMA_V2 = "ruleproof-refutation-v2"
MAX_ATOMS = 256
MAX_CHECK_STATES = 200_000
MAX_TOTAL_STATES = 2_000_000
# Work is charged per explored state as alphabet size times pattern positions, which bounds time
# and memory, not just the number of states.
MAX_STEP_WORK = 2_000_000
MAX_TOTAL_WORK = 400_000_000


def _budget(seconds):
    return [MAX_TOTAL_STATES, MAX_TOTAL_WORK, None if seconds is None else monotonic() + seconds]


def _check_deadline(budget):
    if budget[2] is not None and monotonic() > budget[2]:
        raise CertificateError("certificate check exceeded its time limit")
# Value transformations the independent matcher expands into finite sets of wildcard patterns.
_V2_MODIFIERS = {"all", "cased", "exists", "contains", "startswith", "endswith", "windash",
                 "base64", "base64offset", "wide", "utf16le", "utf16be", "utf16",
                 "lt", "lte", "gt", "gte", "cidr"}
_STAR, _ONE = matcher._STAR, matcher._ONE


class _Atoms:
    def __init__(self, semantic_profile):
        self.profile = semantic_profile
        self.index, self.atoms, self.modes = {}, [], {}

    def add(self, atom):
        if atom not in self.index:
            if len(self.atoms) >= MAX_ATOMS:
                raise CertificateError("certificate atom limit exceeded")
            self.index[atom] = len(self.atoms)
            self.atoms.append(atom)
        return self.index[atom]


def _members(field, mods, value, atoms):
    if "exists" in mods:
        if [m for m in mods if m != "all"] != ["exists"] or type(value) is not bool:
            raise CertificateError("certificate exists requires an unmodified Boolean")
        return [("exists", value)]
    # A decimal is admitted as a comparison bound only (an unquoted YAML decimal loads as
    # Decimal; a quoted bound is refused, as pySigma refuses it). SpelledDecimal keeps its value.
    numeric_bound = isinstance(value, Decimal) and any(m in ("lt", "lte", "gt", "gte") for m in mods)
    if (not (value is None or type(value) in (str, int, bool) or numeric_bound)
            or (isinstance(value, str) and len(value) > MAX_LITERAL_LENGTH)):
        raise CertificateError("certificate values must be bounded strings, integers, Booleans, "
                               "decimal comparison bounds or null")
    try:
        patterns = matcher._value_patterns(tuple(mods), value)
    except (matcher.Undecided, ValueError, TypeError) as exc:
        raise CertificateError(f"value outside the certificate fragment ({exc})") from exc
    out = []
    for pattern in patterns:
        if pattern[0] == "null":
            out.append(("null",))
        elif pattern[0] == "wild":
            cased = pattern[2]
            if atoms.modes.setdefault(field, cased) != cased:
                raise CertificateError("mixed casing on one field is outside the certificate fragment")
            # The case mode is part of the member so that atom identity never merges a cased and
            # a folded pattern (mixed modes on one field are also rejected above).
            out.append(("wild", tuple(None if t is _STAR else 1 if t is _ONE else t for t in pattern[1]), cased))
        elif pattern[0] == "num" and atoms.profile == SCALAR:
            out.append(("num", pattern[1], pattern[2]))
        elif pattern[0] == "cidr" and atoms.profile == SCALAR and pattern[1].version == 4:
            out.append(("cidr", int(pattern[1].network_address), int(pattern[1].broadcast_address)))
        else:
            raise CertificateError("predicate outside the certificate fragment")
    return out


def _search_v2(selection, atoms):
    if isinstance(selection, list) and selection and all(isinstance(item, dict) for item in selection):
        return ("or", [_search_v2(item, atoms) for item in selection])
    if not isinstance(selection, dict) or not selection:
        raise CertificateError("certificate requires nonempty named field maps")
    items = []
    for key, values in selection.items():
        if not isinstance(key, str):
            raise CertificateError("invalid certificate field")
        field, *mods = key.split("|")
        if any(part != part.strip().lower() for part in mods):
            raise CertificateError("modifier outside the certificate fragment")
        if not field or len(set(mods)) != len(mods) or set(mods) - _V2_MODIFIERS:
            raise CertificateError("modifier outside the certificate fragment")
        choices = values if isinstance(values, list) else [values]
        conj = "all" in mods
        if not choices or (conj and not isinstance(values, list)) or len(choices) > MAX_LITERALS:
            raise CertificateError("invalid certificate value list")
        if conj and atoms.profile == INDEXED_VALUES:
            raise CertificateError("indexed certificates do not support 'all'")
        groups = tuple(tuple(_members(field, mods, value, atoms)) for value in choices)
        items.append(("atom", atoms.add((field, conj, groups))))
    return ("and", items)


def _parse_v2(doc, atoms):
    if "correlation" in doc or "filter" in doc:
        raise CertificateError("correlation and external filters are outside the certificate fragment")
    det = doc.get("detection")
    if (not isinstance(det, dict) or "timeframe" in det or
            any(not isinstance(key, str) or not re.fullmatch(r"[^\s|]+", key) for key in det)):
        raise CertificateError("invalid certificate detection mapping")
    conditions = det.get("condition")
    conditions = conditions if isinstance(conditions, list) else [conditions]
    if not conditions:
        raise CertificateError("empty certificate condition")
    try:
        selectors = [matcher._parse_cond(condition, det) for condition in conditions]
    except (matcher.Undecided, ValueError, IndexError, RecursionError) as exc:
        raise CertificateError(f"condition outside the certificate fragment ({exc})") from exc
    return ("or", selectors), {name: _search_v2(value, atoms) for name, value in det.items() if name != "condition"}


def _query_v2(paths, claim, semantic_profile):
    require_profile(semantic_profile)
    if claim not in CLAIMS or len(paths) != (1 if claim == "unsat" else 2):
        raise CertificateError("claim and rule count do not agree")
    digests, docs = zip(*map(_read_rule, paths))
    if len(docs) == 2 and _scope(docs[0]) != _scope(docs[1]):
        raise CertificateError("certificate comparison requires equal logsource scopes")
    for doc in docs:
        logsource = doc.get("logsource", {})
        if not isinstance(logsource, dict) or any(not isinstance(k, str) or not isinstance(v, str)
                                                 for k, v in logsource.items()):
            raise CertificateError("invalid certificate logsource")
    atoms = _Atoms(semantic_profile)
    parsed = [_parse_v2(doc, atoms) for doc in docs]
    header = {"schema": SCHEMA_V2, "claim": claim, "semantic_profile": semantic_profile,
              "rule_sha256": list(digests), "unicode_version": unidata_version, "atoms": len(atoms.atoms)}
    return header, parsed, atoms


def _eval_v2(query, assignment):
    condition, searches = query

    def predicate(tree):
        if tree[0] == "atom":
            return assignment.get(tree[1])
        return matcher._decide((predicate(child) for child in tree[1]), target=tree[0] == "or")

    return matcher._eval_tree(condition, lambda name: predicate(searches[name]))


def _closed_v2(parsed, claim, assignment):
    left = _eval_v2(parsed[0], assignment)
    if claim == "unsat":
        return left is False
    if claim == "subsumes" and left is False:
        return True
    right = _eval_v2(parsed[1], assignment)
    if claim == "subsumes":
        return right is True
    return left is not None and left == right


_FOREVER = frozenset({-1})     # the pattern accepts the current text and every extension of it


class _Automata:
    """Position-set automata for wildcard token tuples (None is '*', 1 is '?').

    A pattern whose position set contains the start of its all-star suffix accepts the text read
    so far and every extension. Its component is replaced by _FOREVER, so states that differ
    only in how such a pattern got there are merged. An empty position set never accepts again.
    """

    def __init__(self, patterns, budget):
        self.patterns = list(dict.fromkeys(patterns))
        chars = {t for p in self.patterns for t in p if isinstance(t, str)}
        fresh = next(chr(c) for c in range(0x10FFFF) if chr(c) not in chars)
        self.alphabet = sorted(chars) + [fresh]
        self.budget = budget
        self.step_cost = len(self.alphabet) * (len(self.patterns) + sum(len(p) + 1 for p in self.patterns))
        if self.step_cost > MAX_STEP_WORK:
            raise CertificateError("certificate emptiness check is too large for its work budget")
        self.tails = []
        for pattern in self.patterns:
            tail = len(pattern)
            while tail and pattern[tail - 1] is None:
                tail -= 1
            self.tails.append(tail if tail < len(pattern) else None)

    def _close(self, k, positions):
        pattern, out, stack = self.patterns[k], set(positions), list(positions)
        while stack:
            i = stack.pop()
            if i < len(pattern) and pattern[i] is None and i + 1 not in out:
                out.add(i + 1)
                stack.append(i + 1)
        tail = self.tails[k]
        return _FOREVER if tail is not None and tail in out else frozenset(out)

    def start(self):
        return tuple(self._close(k, {0}) for k in range(len(self.patterns)))

    def step(self, state, ch):
        out = []
        for k, positions in enumerate(state):
            if positions is _FOREVER or not positions:
                out.append(positions)
                continue
            pattern, nxt = self.patterns[k], set()
            for i in positions:
                if i < len(pattern):
                    token = pattern[i]
                    if token is None:
                        nxt.add(i)
                    elif token == 1 or token == ch:
                        nxt.add(i + 1)
            out.append(self._close(k, nxt))
        return tuple(out)

    def accepted(self, state):
        return {p for p, positions in zip(self.patterns, state)
                if positions is _FOREVER or len(p) in positions}

    def settled(self, state):
        """Patterns accepted for every extension, and patterns that can never accept again."""
        forever = {p for p, positions in zip(self.patterns, state) if positions is _FOREVER}
        dead = {p for p, positions in zip(self.patterns, state) if not positions}
        return forever, dead

    def search(self, goal, judge=None):
        """True if some string reaches a state whose accepted pattern set satisfies goal.

        judge(state), when given, returns True if goal holds for the current text and every
        extension, False if it holds for none of them, and None otherwise."""
        seen = {self.start()}
        frontier = list(seen)
        while frontier:
            state = frontier.pop()
            verdict = judge(state) if judge else None
            if verdict is False:
                continue
            if verdict is True or goal(self.accepted(state)):
                return True
            for ch in self.alphabet:
                nxt = self.step(state, ch)
                if nxt not in seen:
                    self.budget[0] -= 1
                    if self.budget[0] < 0 or len(seen) >= MAX_CHECK_STATES:
                        raise CertificateError("certificate emptiness check exceeds its state budget")
                    self.budget[1] -= self.step_cost
                    if self.budget[1] < 0:
                        raise CertificateError("certificate emptiness check exceeds its work budget")
                    if len(seen) % 256 == 0:
                        _check_deadline(self.budget)
                    seen.add(nxt)
                    frontier.append(nxt)
        return False


def _three(values, conj):
    """Kleene conjunction (conj) or disjunction over True/False/None."""
    values = list(values)
    if conj:
        return False if False in values else None if None in values else True
    return True if True in values else None if None in values else False


def _settled_item(atom, forever, dead):
    """Truth of one item for a text value that holds for every extension, or None."""
    _, conj, groups = atom

    def member(m):
        if m[0] == "exists":
            return m[1]
        if m[0] == "null":
            return False
        return True if m[1] in forever else False if m[1] in dead else None

    return _three((_three(map(member, group), False) for group in groups), conj)


def _item_value(atom, value, accepted):
    """Truth of one item. value is 'missing', 'null', or 'text' with the accepted pattern set."""
    _, conj, groups = atom

    def member(m):
        if m[0] == "exists":
            return (value != "missing") == m[1]
        if m[0] == "null":
            return value in ("missing", "null")
        return value == "text" and m[1] in accepted

    truths = [any(member(m) for m in group) for group in groups]
    return all(truths) if conj else any(truths)


def _ordered_members(atoms, literals):
    return [m for a, _ in literals for g in atoms[a][2] for m in g if m[0] in ("num", "cidr")]


def _representatives(members):
    """Text values that realise every combination of numeric and IPv4 member truths.

    A numeric member's truth depends only on whether the text spells a decimal and on its
    value; an IPv4 member's only on whether the text is a canonical IPv4 address and on its
    integer value. Truths are constant between consecutive bounds (numbers) and between
    consecutive network boundaries (addresses), so one value per region suffices; any other
    text makes every such member false."""
    out = ["x"]
    bounds = sorted({Fraction(m[2]) for m in members if m[0] == "num"})
    points = set(bounds)
    if bounds:
        points.update((bounds[0] - 1, bounds[-1] + 1))
        points.update((a + b) / 2 for a, b in zip(bounds, bounds[1:]))
    for q in sorted(points):
        text = _decimal_text(q)
        if text is not None:
            out.append(text)
    edges = {0, 2 ** 32 - 1}
    for m in members:
        if m[0] == "cidr":
            edges.update(x for x in (m[1], m[2] + 1) if 0 <= x < 2 ** 32)
    if any(m[0] == "cidr" for m in members):
        out.extend(str(ipaddress.IPv4Address(x)) for x in sorted(edges))
    return out


def _decimal_text(q):
    """Positional decimal spelling of a rational with a finite expansion, else None."""
    num, den = q.numerator, q.denominator
    twos = fives = 0
    while den % 2 == 0:
        den //= 2
        twos += 1
    while den % 5 == 0:
        den //= 5
        fives += 1
    if den != 1:
        return None
    scale = max(twos, fives)
    digits = abs(num) * (10 ** scale) // q.denominator
    text = str(digits).rjust(scale + 1, "0")
    text = (text[:-scale] + "." + text[-scale:]) if scale else text
    text = ("-" if num < 0 else "") + text
    if Fraction(Decimal(text)) != q:
        return None
    return text


def _member_truth(m, text):
    """The reference meaning of a numeric or IPv4 member on a present, non-null text value."""
    if m[0] == "num":
        value = matcher._decimal(text)
        if value is None:
            return False
        return {"lt": value < m[2], "lte": value <= m[2], "gt": value > m[2], "gte": value >= m[2]}[m[1]]
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return False
    return address.version == 4 and m[1] <= int(address) <= m[2]


def _item_on_text(atom, text):
    _, conj, groups = atom

    def member(m):
        if m[0] == "exists":
            return m[1]
        if m[0] == "null":
            return False
        return _member_truth(m, text)

    truths = [any(member(m) for m in group) for group in groups]
    return all(truths) if conj else any(truths)


def _realizable(atoms, literals, profile, budget):
    """Can one field take a value making every (atom, truth) literal hold?"""
    if profile == SCALAR and _ordered_members(atoms, literals):
        if any(m[0] == "wild" for a, _ in literals for g in atoms[a][2] for m in g):
            raise CertificateError("wildcard and numeric or cidr predicates on one field are outside the "
                                   "certificate fragment")
        for value in ("missing", "null"):
            if all(_item_value(atoms[a], value, set()) == t for a, t in literals):
                return True
        return any(all(_item_on_text(atoms[a], text) == t for a, t in literals)
                   for text in _representatives(_ordered_members(atoms, literals)))
    if profile == SCALAR:
        for value in ("missing", "null"):
            if all(_item_value(atoms[a], value, set()) == t for a, t in literals):
                return True
        patterns = [m[1] for a, _ in literals for g in atoms[a][2] for m in g if m[0] == "wild"]
        machine = _Automata(patterns, budget)

        def judge(state):
            forever, dead = machine.settled(state)
            truths = [_settled_item(atoms[a], forever, dead) for a, _ in literals]
            if any(v is not None and v != t for v, (_, t) in zip(truths, literals)):
                return False
            return True if None not in truths else None

        return machine.search(lambda acc: all(_item_value(atoms[a], "text", acc) == t for a, t in literals),
                              judge)
    # Indexed values: a finite set of text elements. Without 'all', an item holds iff some
    # element matches one of its wildcard members, or one of its presence members holds.
    if all(_item_value(atoms[a], "missing", set()) == t for a, t in literals):
        return True
    avoid = [m[1] for a, t in literals if not t for g in atoms[a][2] for m in g if m[0] == "wild"]
    for a, t in literals:
        if not t and any(m == ("exists", True) for g in atoms[a][2] for m in g):
            return False                      # a nonempty set satisfies exists: true
    machine_avoid = lambda required: _Automata(avoid + required, budget).search(
        lambda acc: (not required or required[0] in acc) and not acc.intersection(avoid))
    witnessed = False
    for a, t in literals:
        if not t:
            continue
        members = [m for g in atoms[a][2] for m in g]
        if any(m == ("exists", True) for m in members):
            continue
        wild = [m[1] for m in members if m[0] == "wild"]
        if not any(machine_avoid([p]) for p in wild):
            return False
        witnessed = True
    return witnessed or machine_avoid([])


def _empty_check(atoms, assignment, field, profile, budget):
    literals = [(index, truth) for index, truth in assignment.items() if atoms[index][0] == field]
    return bool(literals) and not _realizable(atoms, literals, profile, budget)


def _branch_atom(parsed, table, assignment):
    """Prover heuristic (not trusted): split on an unassigned atom of a still-undecided search,
    preferring fields that already carry assigned atoms so that emptiness closes branches early."""
    pending = []

    def collect(tree):
        if tree[0] == "atom":
            if tree[1] not in assignment:
                pending.append(tree[1])
        else:
            for child in tree[1]:
                collect(child)

    for query in parsed:
        _, searches = query
        for tree in searches.values():
            if _search_value(tree, assignment) is None:
                collect(tree)
    if not pending:
        return next((i for i in range(len(table)) if i not in assignment), None)
    touched = {table[i][0] for i in assignment}
    return min(dict.fromkeys(pending), key=lambda i: (table[i][0] not in touched, i))


def _search_value(tree, assignment):
    if tree[0] == "atom":
        return assignment.get(tree[1])
    return matcher._decide((_search_value(child, assignment) for child in tree[1]), target=tree[0] == "or")


def certify_v2(paths, claim, *, semantic_profile=SCALAR, max_nodes=MAX_NODES, max_seconds=None):
    header, parsed, atoms = _query_v2(paths, claim, semantic_profile)
    table = atoms.atoms
    fields = sorted({atom[0] for atom in table})
    remaining = [min(max_nodes, MAX_NODES)]
    budget = _budget(max_seconds)
    cache = {}
    assignment = {}

    def infeasible_field():
        for field in fields:
            key = (field, frozenset((i, t) for i, t in assignment.items() if table[i][0] == field))
            if key not in cache:
                cache[key] = _empty_check(table, assignment, field, semantic_profile, budget)
            if cache[key]:
                return field
        return None

    def prove():
        remaining[0] -= 1
        if remaining[0] < 0:
            raise CertificateError("certificate node budget exhausted")
        if _closed_v2(parsed, claim, assignment):
            return 0
        field = infeasible_field()
        if field is not None:
            return ["empty", field]
        free = _branch_atom(parsed, table, assignment)
        if free is None:
            raise CertificateError("claim has a counterexample in the item abstraction")
        children = []
        for truth in (False, True):
            assignment[free] = truth
            children.append(prove())
        del assignment[free]
        return [free, *children]

    return dict(header, proof=prove())


def verify_v2(certificate, paths, *, semantic_profile=SCALAR, claim=None, max_seconds=DEFAULT_VERIFY_SECONDS):
    if not isinstance(certificate, dict):
        raise CertificateError("expected a certificate object")
    if claim is not None and claim != certificate.get("claim"):
        raise CertificateError("certificate claim differs from the requested claim")
    header, parsed, atoms = _query_v2(paths, certificate.get("claim"), semantic_profile)
    if not _header_matches(certificate, header):
        raise CertificateError("certificate header, semantic profile or rule digest mismatch")
    table = atoms.atoms
    assignment = {}
    remaining = [MAX_NODES]
    budget = _budget(max_seconds)
    emptiness = {}

    def check(node):
        remaining[0] -= 1
        if remaining[0] < 0:
            raise CertificateError("certificate node budget exhausted")
        if remaining[0] % 256 == 0:
            _check_deadline(budget)
        if type(node) is int and node == 0:
            if not _closed_v2(parsed, header["claim"], assignment):
                raise CertificateError("proof leaf does not close")
            return
        if isinstance(node, list) and len(node) == 2 and node[0] == "empty" and isinstance(node[1], str):
            # Emptiness depends only on the field and the truth values assigned to its atoms, so a
            # result is reused when the same field assignment recurs elsewhere in the tree.
            key = (node[1], frozenset((i, t) for i, t in assignment.items() if table[i][0] == node[1]))
            if key not in emptiness:
                emptiness[key] = _empty_check(table, assignment, node[1], semantic_profile, budget)
            if not emptiness[key]:
                raise CertificateError("claimed unrealizable field assignment is realizable")
            return
        if (not isinstance(node, list) or len(node) != 3 or type(node[0]) is not int
                or not 0 <= node[0] < len(table) or node[0] in assignment):
            raise CertificateError("invalid proof split")
        for truth, child in zip((False, True), node[1:]):
            assignment[node[0]] = truth
            check(child)
        del assignment[node[0]]

    check(certificate["proof"])
    return header
