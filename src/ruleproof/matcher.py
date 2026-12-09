"""Independent reference matcher: evaluates a Sigma rule (raw YAML dict) on ONE concrete event.

Deliberately shares no code with the solver path (no CharSet/NFA/product): it uses Python's `re`
engine, its own wildcard translation, its own modifier handling and its own condition evaluator.
It is the ground truth every witness is replayed through, and it is itself validated against
SigmaHQ's real regression events (experiments/exp_regression_events.py) and against pySigma's
modifier expansions (tests/test_modifiers_vs_pysigma.py).

Returns True / False, or None when the rule uses a construct outside the reference semantics.
"""
from __future__ import annotations
import base64, ipaddress, itertools, re
from decimal import Decimal, InvalidOperation
from functools import lru_cache

from .semantics import SCALAR, require_profile

_NUMBER = re.compile(r"[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][+-]?[0-9]+)?", re.ASCII)
_COMPARISONS = {"lt", "lte", "gt", "gte"}


class Undecided(Exception):
    pass


_EVAL_ERRORS = (Undecided, ValueError, TypeError, KeyError, IndexError, OverflowError,
                RecursionError, re.error, InvalidOperation)


def _fold(text):
    if text.isascii():
        return text.lower()
    out = []
    for ch in text:
        folded = ch.casefold()
        lowered = ch.lower()
        out.append(folded if len(folded) == 1 else lowered if len(lowered) == 1 else ch)
    return "".join(out)


def _text(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float, Decimal)) and _NUMBER.fullmatch(str(value)):
        return str(value)
    raise Undecided("event or rule scalar type")


def _decimal(text):
    clean = text.strip(" \t\n\r\f\v")
    return Decimal(clean) if _NUMBER.fullmatch(clean) else None


def _b64(data):
    return base64.b64encode(data).decode()


_STRING_ONLY = frozenset({"contains", "startswith", "endswith", "windash", "base64", "base64offset",
                          "wide", "utf16le", "utf16be", "utf16", "cased"})


def _value_patterns(mods, value):
    """-> list of (kind, payload): ('re', compiled) | ('null',) | ('exists', bool) | ('num', op, v)."""
    chain = [m for m in mods if m != "all"]
    if len(mods) != len(set(mods)):
        raise Undecided("repeated modifier")
    if value is None:
        if chain:
            raise Undecided("modifier on null")
        return [("null",)]
    if "exists" in chain:
        if chain != ["exists"] or type(value) is not bool:
            raise Undecided("exists takes only a boolean")
        return [("exists", value)]
    if any(op in _COMPARISONS for op in chain):
        if len(chain) != 1 or isinstance(value, (bool, str)):
            raise Undecided("comparison combination")
        bound = _decimal(_text(value))
        if bound is None:
            raise Undecided("comparison requires a finite decimal")
        _, digits, exponent = bound.as_tuple()
        if len(digits) > 512 or abs(exponent) > 1000:
            raise Undecided("comparison bound exceeds decimal limits")
        return [("num", chain[0], bound)]
    if not isinstance(value, str) and any(m in _STRING_ONLY for m in chain):
        raise Undecided("string modifier on a non-string value (pySigma rejects it)")
    if "re" in chain:
        flags = [{"ignorecase": "i", "dotall": "s"}.get(m, m) for m in chain[1:]]
        if (chain[0] != "re" or not set(flags) <= {"i", "s"} or len(set(flags)) != len(flags)
                or not isinstance(value, str)):
            raise Undecided("re combination")
        fl = re.ASCII | (re.I if "i" in flags else 0) | (re.S if "s" in flags else 0)
        return [("re", re.compile(value, fl))]
    if "cidr" in chain:
        if chain != ["cidr"] or not isinstance(value, str):
            raise Undecided("cidr combination")
        net = ipaddress.ip_network(value, strict=False)
        if net.version != 4:
            raise Undecided("IPv6")
        return [("cidr", net)]
    vals = [_tokens_of(_text(value))]
    applied = []
    cased = "cased" in mods
    STAR = _STAR
    for m in mods:
        if m in ("all", "cased"):
            continue
        if m == "contains":
            vals = [([] if v[:1] == [STAR] else [STAR]) + v + ([] if v[-1:] == [STAR] else [STAR]) for v in vals]
        elif m == "startswith":
            vals = [v + ([] if v[-1:] == [STAR] else [STAR]) for v in vals]
        elif m == "endswith":
            vals = [([] if v[:1] == [STAR] else [STAR]) + v for v in vals]
        elif m == "windash":
            vals = [w for v in vals for w in _windash_tokens(v)]
        elif m in ("wide", "utf16le", "utf16be", "utf16"):
            if "windash" in applied and len(vals) > 1:
                raise Undecided("encoding a windash expansion")
            codec = "utf-16be" if m == "utf16be" else "utf-16le"
            nv = []
            for v in vals:
                t = []
                for x in v:
                    t.extend(list(x.encode(codec).decode("utf-8")) if isinstance(x, str) else [x])
                nv.append((["\ufeff"] if m == "utf16" else []) + t)
            vals = nv
        elif m in ("base64", "base64offset"):
            nv = []
            for v in vals:
                if any(not isinstance(x, str) for x in v):
                    raise Undecided("base64 of wildcard")
                data = "".join(v).encode("utf-8")
                if "utf16" in applied and data.startswith("\ufeff".encode()):
                    data = b"\xff\xfe" + data[3:]
                if m == "base64":
                    nv.append(list(_b64(data)))
                else:
                    # independent derivation: encode at the 3 byte alignments, keep only the
                    # characters fully determined by `data` itself
                    for i in range(3):
                        enc = _b64(b"\0" * i + data)
                        start = (0, 2, 3)[i]
                        total = i + len(data)
                        stop = len(enc) if total % 3 == 0 else (total // 3) * 4 + (total % 3)
                        nv.append(list(enc[start:stop]))
            vals = nv
        else:
            raise Undecided(f"modifier {m}")
        applied.append(m)
    out, seen = [], set()
    for v in vals:
        rx = _wild_pattern(v, cased)
        if rx not in seen:
            seen.add(rx)
            out.append(("wild", rx, cased))
    return out


_STAR, _ONE = object(), object()


def _wild_pattern(tokens, cased):
    return tuple(x if cased or x is _STAR or x is _ONE else _fold(x) for x in tokens)


def _wild_match(pattern, text):
    # Retry only from the last star. Every earlier star already has its shortest
    # successful match, so extending one of them cannot unblock the current suffix.
    p = s = 0
    star = -1
    retry = 0
    while s < len(text):
        if p < len(pattern) and (pattern[p] is _ONE or pattern[p] == text[s]):
            p += 1
            s += 1
        elif p < len(pattern) and pattern[p] is _STAR:
            star, retry = p, s
            p += 1
        elif star >= 0:
            retry += 1
            s, p = retry, star + 1
        else:
            return False
    return all(token is _STAR for token in pattern[p:])


def _tokens_of(s):
    out = []
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s) and s[i + 1] in "*?\\":
            out.append(s[i + 1]); i += 2; continue
        out.append(_STAR if c == "*" else _ONE if c == "?" else c)
        i += 1
    return out


def _windash_tokens(v):
    runs, cur = [], []
    for x in v:
        if isinstance(x, str):
            cur.append(x)
        else:
            runs.append(cur); runs.append(x); cur = []
    runs.append(cur)
    hits = []
    for ri, run in enumerate(runs):
        if isinstance(run, list):
            for m in re.finditer(r"\B[-/]\b", "".join(run)):
                hits.append((ri, m.start()))
    if len(hits) > 3:
        raise Undecided("windash > 3")
    res = []
    for combo in itertools.product("-/\u2013\u2014\u2015", repeat=len(hits)):
        rr = [list(r) if isinstance(r, list) else r for r in runs]
        for (ri, pos), ch in zip(hits, combo):
            rr[ri][pos] = ch
        flat = []
        for r in rr:
            flat.extend(r if isinstance(r, list) else [r])
        res.append(flat)
    return res


def _match_pat(pat, present, ev):
    k = pat[0]
    if k == "null":
        return ev is None
    if k == "exists":
        return present == pat[1]
    if ev is None:
        return False
    text = _text(ev)
    if k == "num":
        v = _decimal(text)
        if v is None:
            return False
        op, b = pat[1], pat[2]
        return {"lt": v < b, "lte": v <= b, "gt": v > b, "gte": v >= b}[op]
    if k == "cidr":
        try:
            return ipaddress.ip_address(text) in pat[1]
        except ValueError:
            return False
    if k == "re":
        return bool(pat[1].search(text))
    return _wild_match(pat[1], text if pat[2] else _fold(text))


def _values(value, semantic_profile):
    if semantic_profile == SCALAR:
        return [] if value is None else [value]
    values = value if isinstance(value, list) else [value]
    nonnull = [element for element in values if element is not None]
    if any(not isinstance(element, (str, bool, int, float, Decimal)) for element in nonnull):
        raise Undecided("indexed values must be flat scalars")
    return nonnull


def _matches_value(pat, present, value, semantic_profile):
    if semantic_profile == SCALAR:
        return _match_pat(pat, present, value)
    values = _values(value, semantic_profile)
    if pat[0] in {"null", "exists"}:
        return _match_pat(pat, bool(values), None if not values else values[0])

    def test(element):
        try:
            return _match_pat(pat, True, element)
        except _EVAL_ERRORS:
            return None

    return _decide((test(element) for element in values), target=True)


def _match_item(event, key, value, semantic_profile=SCALAR):
    if not isinstance(key, str):
        return None
    fname, *mods = key.split("|")
    if any(m != m.strip().lower() for m in mods):
        return None
    if fname == "":
        return None
    if "all" in mods and not isinstance(value, list):
        return None
    vals = value if isinstance(value, list) else [value]
    if not vals:
        return None
    present = fname in event
    ev = event.get(fname)

    def one(v):
        try:
            # Numerically equal decimals (1.0, 1.00, 1E+1, 10.0) compare and hash equal but spell
            # different strings, so the spelling is part of the cache key.
            spelling = str(v) if isinstance(v, Decimal) else None
            patterns = _cached_patterns(tuple(mods), type(v), v, spelling)
            return _decide((_matches_value(p, present, ev, semantic_profile) for p in patterns), target=True)
        except _EVAL_ERRORS:
            return None

    return _decide((one(v) for v in vals), target="all" not in mods)


@lru_cache(maxsize=65536)
def _cached_patterns(mods, value_type, value, spelling=None):
    return _value_patterns(mods, value)


@lru_cache(maxsize=16384)
def _keyword_pattern(value):
    return (_STAR, *_wild_pattern(_tokens_of(value), False), _STAR)


def _decide(values, *, target):
    """Strong Kleene AND/OR. A decisive operand can settle an unknown sibling."""
    undecided = False
    for val in values:
        if val is target:
            return target
        undecided |= val is None
    return None if undecided else not target


def _match_keyword(event, v, semantic_profile):
    if not isinstance(v, str):
        return None
    rx = _keyword_pattern(v)

    def matches(value):
        try:
            return _wild_match(rx, _fold(_text(value)))
        except _EVAL_ERRORS:
            return None

    return _decide((matches(x) for value in event.values()
                    for x in _values(value, semantic_profile)), target=True)


def _match_search(event, val, semantic_profile=SCALAR):
    if isinstance(val, dict):
        return _decide((_match_item(event, k, v, semantic_profile) for k, v in val.items()), target=False) if val else None
    if isinstance(val, list):
        return _decide((_match_search(event, x, semantic_profile) if isinstance(x, dict)
                        else _match_keyword(event, x, semantic_profile)
                        for x in val), target=True) if val else None
    return None


# ---- condition evaluator (own tokenizer/parser) ------------------------------
def _tokens(c):
    return re.findall(r"\(|\)|[^\s()]+", c)


_KEYWORDS = {"and", "or", "not", "of", "all", "any", "them"}


def _parse_cond(cond, det):
    if not isinstance(cond, str) or "|" in cond:
        raise Undecided("condition")
    toks = _tokens(cond)
    if any(t.lower() in _KEYWORDS and t != t.lower() for t in toks):
        raise Undecided("condition keywords must be lower case")
    ids = [k for k in det if k != "condition"]

    def sel(pattern):
        if any(char in pattern for char in "?[]()"):
            raise Undecided("identifier wildcard")
        valid = [i for i in ids if pattern.startswith("_") or not i.startswith("_")]
        if pattern.lower() == "them":
            return valid
        regex = ".*".join(re.escape(part) for part in pattern.split("*"))
        return [i for i in valid if re.fullmatch(regex, i)]

    pos = [0]

    def peek():
        return toks[pos[0]].lower() if pos[0] < len(toks) else None

    def nxt():
        t = toks[pos[0]]; pos[0] += 1; return t

    def p_or():
        a = [p_and()]
        while peek() == "or":
            nxt(); a.append(p_and())
        return a[0] if len(a) == 1 else ("or", a)

    def p_and():
        a = [p_not()]
        while peek() == "and":
            nxt(); a.append(p_not())
        return a[0] if len(a) == 1 else ("and", a)

    def p_not():
        negate = False
        while peek() == "not":
            nxt()
            negate = not negate
        item = p_atom()
        if negate:
            return item[1] if item[0] == "not" else ("not", item)
        return item

    def p_atom():
        t = nxt()
        if t == "(":
            e = p_or()
            if nxt() != ")":
                raise Undecided("missing closing parenthesis")
            return e
        if t.lower() in {"and", "or", ")"}:
            raise Undecided("unexpected operator")
        if peek() == "of":
            nxt()
            pat = nxt()
            q = t.lower()
            count = -1 if q == "all" else 1 if q in ("any", "1") else 0
            targets = sel(pat)
            if not count or not targets:
                raise Undecided("invalid quantifier")
            return ("of", len(targets) if count == -1 else count, targets)
        if t not in ids or not re.fullmatch(r"[A-Za-z0-9_-]+", t):
            raise Undecided("unknown identifier or one outside pySigma's identifier grammar")
        return ("id", t)

    tree = p_or()
    if pos[0] != len(toks):
        raise Undecided("trailing tokens")
    return tree


def _has_negation(tree):
    if tree[0] == "not":
        return True
    return tree[0] in {"and", "or"} and any(_has_negation(child) for child in tree[1])


def _shadow(tree):
    if tree[0] == "not":
        if _has_negation(tree[1]):
            raise Undecided("nested mixed-polarity exclusion")
        return ("true",)
    if tree[0] in {"and", "or"}:
        return (tree[0], [_shadow(child) for child in tree[1]])
    return tree


def _eval_tree(tree, ident):
    op = tree[0]
    if op == "id":
        return ident(tree[1])
    if op == "not":
        value = _eval_tree(tree[1], ident)
        return None if value is None else not value
    if op in {"and", "or"}:
        return _decide((_eval_tree(child, ident) for child in tree[1]), target=op == "or")
    if op == "of":
        count, names = tree[1:]
        if count > len(names):
            return False
        hits, possible = 0, len(names)
        for name in names:
            value = ident(name)
            hits += value is True
            possible -= value is False
            if hits >= count:
                return True
            if possible < count:
                return False
        return None
    if op in {"true", "false"}:
        return op == "true"
    raise Undecided(op)


def _identifier_matcher(det, event, semantic_profile):
    @lru_cache(maxsize=None)
    def ident(name):
        return _match_search(event, det[name], semantic_profile)
    return ident


def evaluate(rule_doc: dict, event: dict, shadow: bool = False, *, semantic_profile=SCALAR):
    """True/False, or None if outside the reference semantics."""
    require_profile(semantic_profile)
    try:
        if (not isinstance(event, dict) or any(not isinstance(k, str) for k in event)
                or not isinstance(rule_doc, dict)):
            return None
        if "correlation" in rule_doc or "filter" in rule_doc:
            return None
        det = rule_doc["detection"]
        if not isinstance(det, dict) or "timeframe" in det or any(
                not isinstance(k, str) or re.fullmatch(r"[^\s|]+", k) is None for k in det):
            return None
        cond = det.get("condition")
        conds = cond if isinstance(cond, list) else [cond]
        if not conds:
            return None
        trees = [_parse_cond(c, det) for c in conds]
        if shadow:
            trees = [_shadow(tree) for tree in trees]
        ident = _identifier_matcher(det, event, semantic_profile)
        return _decide((_eval_tree(tree, ident) for tree in trees), target=True)
    except _EVAL_ERRORS:
        return None


def refusal(rule_doc, *, semantic_profile=SCALAR):
    """Why the rule is outside the matcher's reference semantics, or None when it is inside.

    It checks the rule alone, with the same parser and pattern compiler evaluate() uses, so an
    undetermined replay can name a construct the matcher cannot evaluate (for example "re
    combination" or "identifier wildcard") instead of only that it happened. It looks at the whole
    rule: the construct it names may sit in a selection that a particular event never reached.
    It never raises."""
    require_profile(semantic_profile)
    try:
        if not isinstance(rule_doc, dict):
            return "the rule is not a mapping"
        if "correlation" in rule_doc or "filter" in rule_doc:
            return "correlation and filter rules are outside the reference semantics"
        det = rule_doc.get("detection")
        if not isinstance(det, dict):
            return "the detection section is not a mapping"
        if "timeframe" in det:
            return "timeframe is outside the reference semantics"
        bad = [k for k in det if not isinstance(k, str) or re.fullmatch(r"[^\s|]+", k) is None]
        if bad:
            return "invalid search identifier " + repr(bad[0])
        cond = det.get("condition")
        conds = cond if isinstance(cond, list) else [cond]
        if not conds:
            return "empty condition"
        for c in conds:
            _parse_cond(c, det)
        for name, search in det.items():
            if name == "condition":
                continue
            maps = [search] if isinstance(search, dict) else search if isinstance(search, list) else None
            if not maps or not search:
                return f"search {name!r} is empty or not a mapping or list"
            for item in maps:
                if not isinstance(item, dict):
                    if not isinstance(item, str):
                        return f"keyword in {name!r} is not a string"
                    continue
                if not item:
                    return f"empty mapping in {name!r}"
                for key, value in item.items():
                    if not isinstance(key, str):
                        return f"invalid field key {key!r}"
                    fname, *mods = key.split("|")
                    if fname == "" or any(m != m.strip().lower() for m in mods):
                        return f"invalid field key {key!r}"
                    if "all" in mods and not isinstance(value, list):
                        return f"all modifier without a list on {key!r}"
                    if isinstance(value, list) and not value:
                        return f"empty value list on {key!r}"
                    for v in (value if isinstance(value, list) else [value]):
                        _value_patterns(tuple(mods), v)
        return None
    except Undecided as exc:
        return str(exc)
    except IndexError:
        return "the condition ends early"
    except Exception as exc:  # a diagnostic: any failure to compile the rule is itself the reason
        return f"{type(exc).__name__}: {exc}"


def evaluate_guard(rule_doc, guard, event, *, semantic_profile=SCALAR):
    """Replay an exclusion guard over the original, independently matched identifiers."""
    require_profile(semantic_profile)
    try:
        return _eval_tree(guard, _identifier_matcher(rule_doc["detection"], event, semantic_profile))
    except _EVAL_ERRORS:
        return None


def evaluate_search(rule_doc: dict, ident: str, event: dict, *, semantic_profile=SCALAR):
    require_profile(semantic_profile)
    try:
        if not isinstance(event, dict):
            return None
        return _match_search(event, rule_doc["detection"][ident], semantic_profile)
    except _EVAL_ERRORS:
        return None


def _safe_search(event, search, *, semantic_profile=SCALAR):
    try:
        return _match_search(event, search, semantic_profile) is True
    except _EVAL_ERRORS:
        return False
