"""Concrete matcher: match(rule, event) -> True / False / None.

Implemented directly on the rule atoms (no IR, no solver):
  * wildcards: per-code-point fold of value and pattern, then a Python regex fullmatch
  * re: Python re.search with re.ASCII (+ I, S)
  * numbers: decimal.Decimal on canonical decimal spellings
  * cidr: ipaddress on canonical dotted-decimal IPv4
`None` means undecided (ambiguous number spelling, unsupported rule or event).
"""

import ipaddress
import json
import re
import unicodedata
from decimal import Decimal
from functools import lru_cache

from .casefold import fold_str
from .errors import Unsupported
from .model import WAtom, NullAtom, ExistsAtom, ReAtom, CidrAtom, NumAtom, evaluate
from .regexfrag import python_flags
from .wildcard import DASH_CHARS

_CANON_NUM = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")
_CANON_IP = re.compile(r"(?:0|[1-9][0-9]{0,2})\.(?:0|[1-9][0-9]{0,2})\.(?:0|[1-9][0-9]{0,2})\.(?:0|[1-9][0-9]{0,2})")


@lru_cache(maxsize=None)
def _wild_regex(pattern, cased):
    parts = []
    for sym in pattern:
        k = sym[0]
        if k == "lit":
            ch = sym[1] if cased else fold_str(sym[1])
            parts.append(re.escape(ch))
        elif k == "any":
            parts.append(".")
        elif k == "star":
            parts.append(".*")
        elif k == "dash":
            ds = DASH_CHARS if cased else [fold_str(d) for d in DASH_CHARS]
            parts.append("(?:" + "|".join(re.escape(d) for d in ds) + ")")
        else:  # pragma: no cover
            raise ValueError(k)
    return re.compile("".join(parts), re.DOTALL)


def wildcard_match(pattern, value: str, cased: bool) -> bool:
    v = value if cased else fold_str(value)
    return _wild_regex(pattern, cased).fullmatch(v) is not None


@lru_cache(maxsize=None)
def _compiled_re(pattern, i, s):
    return re.compile(pattern, python_flags(i, s))


def is_ambiguous_number(v: str) -> bool:
    if _CANON_NUM.fullmatch(v):
        return False
    if any(unicodedata.category(c) == "Nd" for c in v):
        return True
    f = fold_str(v)
    return "inf" in f or "nan" in f


def num_compare(op, v: str, bound: Decimal):
    if _CANON_NUM.fullmatch(v):
        x = Decimal(v)
        return {"lt": x < bound, "lte": x <= bound, "gt": x > bound, "gte": x >= bound}[op]
    if is_ambiguous_number(v):
        return None
    return False


def cidr_match(network: str, v: str) -> bool:
    if not _CANON_IP.fullmatch(v):
        return False
    octs = [int(x) for x in v.split(".")]
    if any(o > 255 for o in octs):
        return False
    return ipaddress.IPv4Address(v) in ipaddress.IPv4Network(network)


_MISSING = object()


def eval_atom(a, event):
    if isinstance(a, WAtom):
        if a.field is None:
            return any(isinstance(v, str) and wildcard_match(a.pattern, v, a.cased)
                       for v in event.values())
        v = event.get(a.field, _MISSING)
        if not isinstance(v, str):
            return False
        return wildcard_match(a.pattern, v, a.cased)
    if isinstance(a, NullAtom):
        return event.get(a.field, None) is None
    if isinstance(a, ExistsAtom):
        return (a.field in event) == a.value
    v = event.get(a.field, _MISSING)
    if not isinstance(v, str):
        return False
    if isinstance(a, ReAtom):
        return _compiled_re(a.pattern, a.ignorecase, a.dotall).search(v) is not None
    if isinstance(a, CidrAtom):
        return cidr_match(a.network, v)
    if isinstance(a, NumAtom):
        return num_compare(a.op, v, a.bound)
    raise TypeError(a)  # pragma: no cover


def check_event(event):
    if not isinstance(event, dict):
        raise Unsupported("event is not a JSON object")
    for k, v in event.items():
        if not isinstance(k, str):
            raise Unsupported("event key is not a string")
        if v is not None and not isinstance(v, str):
            raise Unsupported(f"event field {k!r}: value is not string/null after projection")


def match_formula(formula, event):
    check_event(event)
    return evaluate(formula, lambda a: eval_atom(a, event))


def match(rule, event):
    """True / False, or None when the rule is unsupported or the result is undecided."""
    if rule.formula is None:
        return None
    try:
        return match_formula(rule.formula, event)
    except Unsupported:
        return None


def _reject_dups(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise Unsupported(f"duplicate key {k!r} in event JSON")
        out[k] = v
    return out


def _bad_float(s):
    raise Unsupported(f"non-integer JSON number {s!r}: text projection undefined here")


def _bad_const(s):
    raise Unsupported(f"non-finite JSON number {s!r}")


def project_event(obj):
    """Project a parsed JSON object onto the scalar-v1 event model (strings / null)."""
    if not isinstance(obj, dict):
        raise Unsupported("event is not a JSON object")
    out = {}
    for k, v in obj.items():
        if v is None or isinstance(v, str):
            out[k] = v
        elif isinstance(v, bool):
            out[k] = "true" if v else "false"
        elif isinstance(v, int):
            out[k] = str(v)
        else:
            raise Unsupported(f"event field {k!r} holds {type(v).__name__}; outside scalar-v1")
    return out


def load_event_text(text: str):
    obj = json.loads(text, object_pairs_hook=_reject_dups, parse_float=_bad_float,
                     parse_constant=_bad_const)
    return project_event(obj)


def load_event(path: str):
    with open(path, "r", encoding="utf-8") as f:
        return load_event_text(f.read())
