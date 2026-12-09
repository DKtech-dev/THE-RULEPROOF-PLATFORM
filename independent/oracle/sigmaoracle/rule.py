"""Rule loading: top-level checks, search identifiers, modifiers -> atoms, condition -> formula."""

import base64
import ipaddress
from dataclasses import dataclass, field as dfield
from decimal import Decimal
from typing import Optional

from . import wildcard as W
from .condition import parse_condition
from .errors import Unsupported, malformed
from .model import (WAtom, NullAtom, ExistsAtom, ReAtom, CidrAtom, NumAtom,
                    atom, mk_and, mk_or, mk_not, atoms_of)
from .yamlload import YInt, YBool, YDec, Ambiguous, load_yaml_file, load_yaml_text

MAX_DASH_POSITIONS = 8
KNOWN_STRING_MODS = {"contains", "startswith", "endswith", "all", "cased", "windash",
                     "base64", "base64offset", "wide", "utf16le", "utf16be"}
ENCODINGS = {"base64", "base64offset", "wide", "utf16le", "utf16be"}
POSITION = {"contains", "startswith", "endswith"}
NUMERIC = {"lt", "lte", "gt", "gte"}
REGEX_FLAGS = {"i": "i", "ignorecase": "i", "s": "s", "dotall": "s"}
KNOWN_UNSUPPORTED = {"m", "multiline", "utf16", "neq", "fieldref", "expand", "minute", "hour",
                     "day", "week", "month", "year"}


@dataclass
class Rule:
    path: Optional[str]
    title: Optional[str]
    logsource: Optional[dict]
    formula: Optional[tuple] = None
    unsupported: Optional[str] = None
    unsupported_kind: Optional[str] = None
    notes: list = dfield(default_factory=list)

    @property
    def supported(self):
        return self.formula is not None

    def atoms(self):
        return atoms_of(self.formula) if self.formula is not None else []


# ----------------------------------------------------------------------------------------
# values

def _value_text(v, for_what):
    """Text of a scalar rule value used in string matching."""
    if isinstance(v, str):
        return v, True
    if isinstance(v, YInt):
        return str(v.value), False
    if isinstance(v, YBool):
        return ("true" if v.value else "false"), False
    if isinstance(v, YDec):
        if repr(float(v.text)) != v.text:
            raise Unsupported(f"decimal {v.text!r} has a different YAML 1.1 spelling "
                              f"({repr(float(v.text))}); unsupported in {for_what}")
        return v.text, False
    if isinstance(v, Ambiguous):
        raise Unsupported(f"ambiguous plain YAML scalar {v.text!r}: {v.reason}")
    if v is None:
        raise Unsupported(f"null inside a value list / with modifiers in {for_what}")
    raise Unsupported(f"nested value {type(v).__name__} in {for_what}")


def _string_alternatives(fieldname, v, mods):
    """Apply string modifiers in order.  Returns list of patterns (OR) for one value."""
    text, is_str = _value_text(v, "string matching")
    if not is_str and any(m not in ("cased", "all") for m in mods):
        raise Unsupported("string-transforming modifier on a non-string (number/boolean) value")
    alts = [W.parse(text)]
    had_dash = False
    had_encoding = False
    for m in mods:
        if m in ("cased", "all"):
            continue
        if m == "windash":
            if had_encoding:
                raise Unsupported("windash after an encoding modifier")
            new = []
            for p in alts:
                q, n = W.windash(p)
                if n > MAX_DASH_POSITIONS:
                    raise Unsupported(f"windash with {n} dash positions exceeds {MAX_DASH_POSITIONS}", "budget")
                had_dash = had_dash or n > 0
                new.append(q)
            alts = new
        elif m in ENCODINGS:
            if had_dash:
                raise Unsupported("encoding a windash expansion is unsupported")
            new = []
            for p in alts:
                if not W.is_literal(p):
                    raise Unsupported(f"{m} on wildcard input is unsupported")
                s = W.literal_text(p)
                if not s.isascii():
                    raise Unsupported(f"{m} on non-ASCII input is unsupported")
                if any(c in s for c in "*?\\"):
                    raise Unsupported(f"{m} on input containing '*', '?' or '\\' is unsupported")
                if m in ("wide", "utf16le"):
                    new.append(W.literal(s.encode("utf-16le").decode("utf-8")))
                elif m == "utf16be":
                    new.append(W.literal(s.encode("utf-16be").decode("utf-8")))
                elif m == "base64":
                    new.append(W.literal(base64.b64encode(s.encode("utf-8")).decode("ascii")))
                else:  # base64offset, pySigma's three alignment fragments
                    b = s.encode("utf-8")
                    start = (0, 2, 3)
                    end = (None, -3, -2)
                    for i in range(3):
                        frag = base64.b64encode(i * b" " + b)[start[i]:end[(len(b) + i) % 3]].decode("ascii")
                        new.append(W.literal(frag))
            alts = new
            had_encoding = True
        elif m == "contains":
            alts = [W.add_star_right(W.add_star_left(p)) for p in alts]
        elif m == "startswith":
            alts = [W.add_star_right(p) for p in alts]
        elif m == "endswith":
            alts = [W.add_star_left(p) for p in alts]
        else:  # pragma: no cover
            raise Unsupported(f"modifier {m!r}")
    # dedupe preserving order
    seen, out = set(), []
    for p in alts:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def _check_mods(mods):
    for m in mods:
        if m != m.lower() or m.strip() != m:
            raise Unsupported(f"modifier {m!r} is not spelled in lower case")
        if m in KNOWN_UNSUPPORTED:
            raise Unsupported(f"modifier {m!r} is not supported")
        if m not in KNOWN_STRING_MODS | NUMERIC | set(REGEX_FLAGS) | {"re", "cidr", "exists"}:
            raise Unsupported(f"unknown modifier {m!r}")
    if len(set(mods)) != len(mods):
        raise Unsupported("repeated modifier")


def _field_item(key, value):
    parts = key.split("|")
    fname, mods = parts[0], parts[1:]
    if fname == "":
        raise Unsupported("field-less modifier key")
    _check_mods(mods)
    modset = set(mods)
    values = value if isinstance(value, list) else [value]
    is_list = isinstance(value, list)
    if is_list and not values:
        raise Unsupported("empty value list")
    for v in values:
        if isinstance(v, (list, dict)):
            raise Unsupported("nested value inside a detection item")
    use_all = "all" in modset

    if "exists" in modset:
        if mods != ["exists"]:
            raise Unsupported("exists combined with other modifiers")
        if is_list or not isinstance(value, YBool):
            raise Unsupported("exists requires a single boolean true/false")
        return atom(ExistsAtom(fname, value.value))

    if use_all and not is_list:
        raise Unsupported("'all' modifier on a single (non-list) value")
    combine = mk_and if use_all else mk_or

    if "re" in modset:
        others = modset - {"re", "all"}
        if not others <= set(REGEX_FLAGS):
            raise Unsupported(f"re combined with {sorted(others - set(REGEX_FLAGS))}")
        flags = {REGEX_FLAGS[m] for m in others}
        if len(flags) != len(others):
            raise Unsupported("duplicate regex flag spelling")
        from .regexfrag import translate  # admission check
        out = []
        for v in values:
            if not isinstance(v, str):
                raise Unsupported("re value is not a string")
            translate(v, "i" in flags, "s" in flags)
            out.append(atom(ReAtom(fname, v, "i" in flags, "s" in flags)))
        return combine(out)
    if modset & set(REGEX_FLAGS):
        raise Unsupported("regex flag modifier without re")

    if "cidr" in modset:
        if mods != ["cidr"]:
            raise Unsupported("cidr combined with other modifiers")
        out = []
        for v in values:
            if not isinstance(v, str):
                raise Unsupported("cidr value is not a string")
            if ":" in v:
                raise Unsupported("IPv6 cidr is not supported")
            try:
                net = ipaddress.IPv4Network(v, strict=True)
            except ValueError as e:
                raise Unsupported(f"cidr value {v!r} not a strict IPv4 network: {e}")
            out.append(atom(CidrAtom(fname, net.with_prefixlen)))
        return mk_or(out)

    if modset & NUMERIC:
        if len(mods) != 1:
            raise Unsupported("comparison modifier combined with other modifiers")
        op = mods[0]
        out = []
        for v in values:
            if isinstance(v, YInt):
                b = Decimal(v.value)
            elif isinstance(v, YDec):
                b = v.value
            else:
                raise Unsupported(f"{op} bound is not a plain YAML number")
            t = b.as_tuple()
            if len(t.digits) > 512 or abs(t.exponent) > 1000:
                raise Unsupported("comparison bound exceeds digit/scale limits", "budget")
            out.append(atom(NumAtom(fname, op, b)))
        return mk_or(out)

    # string matching
    pos = modset & POSITION
    if len(pos) > 1:
        raise Unsupported("more than one of contains/startswith/endswith")
    if not is_list and value is None:
        if mods:
            raise Unsupported("null value with modifiers")
        return atom(NullAtom(fname))
    cased = "cased" in modset
    per_value = []
    for v in values:
        if v is None:
            raise Unsupported("null inside a value list")
        alts = _string_alternatives(fname, v, mods)
        per_value.append(mk_or([atom(WAtom(fname, p, cased)) for p in alts]))
    return combine(per_value)


def _keyword(v):
    if isinstance(v, (dict, list)):
        raise Unsupported("nested keyword value")
    text, _ = _value_text(v, "keyword")
    p = W.add_star_right(W.add_star_left(W.parse(text)))
    return atom(WAtom(None, p, False))


def build_search(name, d):
    if isinstance(d, dict):
        if not d:
            raise Unsupported(f"empty search {name!r}")
        return mk_and([_field_item(k, v) for k, v in d.items()])
    if isinstance(d, list):
        if not d:
            raise Unsupported(f"empty search {name!r}")
        out = []
        for el in d:
            if isinstance(el, dict):
                if not el:
                    raise Unsupported(f"empty map in search {name!r}")
                out.append(mk_and([_field_item(k, v) for k, v in el.items()]))
            else:
                out.append(_keyword(el))
        return mk_or(out)
    raise Unsupported(f"search {name!r} is a scalar ({type(d).__name__}); only maps and lists supported")


def _cond_to_formula(ast, searches):
    k = ast[0]
    if k == "id":
        return searches[ast[1]]
    if k == "not":
        return mk_not(_cond_to_formula(ast[1], searches))
    xs = [_cond_to_formula(x, searches) for x in ast[1]]
    return mk_and(xs) if k == "and" else mk_or(xs)


def _cond_ids(ast, out):
    if ast[0] == "id":
        out.add(ast[1])
    elif ast[0] == "not":
        _cond_ids(ast[1], out)
    else:
        for x in ast[1]:
            _cond_ids(x, out)
    return out


def build_rule(doc, path=None) -> Rule:
    if not isinstance(doc, dict):
        raise malformed("rule document is not a mapping")
    if "action" in doc:
        raise Unsupported("collection action documents are not supported")
    for k in ("correlation", "filter"):
        if k in doc:
            raise Unsupported(f"{k} rules are not supported")
    title = doc.get("title") if isinstance(doc.get("title"), str) else None
    logsource = doc.get("logsource")
    if logsource is not None and not isinstance(logsource, dict):
        raise malformed("logsource is not a mapping")
    rule = Rule(path, title, logsource)
    det = doc.get("detection")
    if not isinstance(det, dict):
        raise malformed("detection missing or not a mapping")
    if "timeframe" in det:
        raise Unsupported("timeframe is not supported")
    if "condition" not in det:
        raise malformed("detection has no condition")
    cond = det["condition"]
    ids = [k for k in det if k != "condition"]
    if isinstance(cond, str):
        conds = [cond]
    elif isinstance(cond, list) and cond and all(isinstance(c, str) for c in cond):
        conds = cond
    else:
        raise malformed("condition must be a string or a non-empty list of strings")
    asts = [parse_condition(c, ids) for c in conds]
    used = set()
    for a in asts:
        _cond_ids(a, used)
    searches = {}
    for name in ids:
        if name in used:
            searches[name] = build_search(name, det[name])
        else:
            try:
                build_search(name, det[name])
            except Unsupported as e:
                rule.notes.append(f"unreferenced search {name!r} not supported: {e.reason}")
    rule.formula = mk_or([_cond_to_formula(a, searches) for a in asts])
    return rule


def _wrap(load, path):
    try:
        doc = load()
        return build_rule(doc, path)
    except Unsupported as e:
        title = None
        return Rule(path, title, None, None, e.reason, e.kind)


def load_rule(path: str) -> Rule:
    r = _wrap(lambda: load_yaml_file(path), path)
    if r.logsource is None and r.formula is None:
        # try to recover logsource / title for reporting
        try:
            doc = load_yaml_file(path)
            if isinstance(doc, dict):
                r.title = doc.get("title") if isinstance(doc.get("title"), str) else None
                if isinstance(doc.get("logsource"), dict):
                    r.logsource = doc["logsource"]
        except Unsupported:
            pass
    return r


def load_rule_text(text: str, path=None) -> Rule:
    return _wrap(lambda: load_yaml_text(text), path)
