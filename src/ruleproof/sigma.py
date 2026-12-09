"""Sigma rule loading and compilation into exact boolean formulas over field atoms.

This module defines RuleProof's *reference semantics* for Sigma (documented in
docs/concepts/semantics.md). Every construct is either modelled exactly or turned into an
explicit UNSUPPORTED atom carrying a reason. An unsupported atom never yields a witness; the
solver treats it as UNKNOWN in the field theory, and two atoms are the same variable only when
they denote the identical construct (same field, modifiers and values).
"""
from __future__ import annotations
import base64, copy, ipaddress, itertools, re
from dataclasses import dataclass, field as dfield
from functools import lru_cache
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from typing import Any, Optional

import yaml

from .charset import CharSet
from .logic import And, Or, Not, TRUE, FALSE
from .regex import parse_regex, build_nfa, Unsupported

MAX_RULE_BYTES = 1_000_000
MAX_VALUES_PER_ITEM = 5_000
MAX_N_OF_COMBINATIONS = 2_000
KEYWORD_FIELD = None  # no real event field can collide with the keyword quantifier
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z", re.ASCII)


# ---------------------------------------------------------------------------
# Safe YAML loading (no aliases -> no billion-laughs expansion; size limit)
# ---------------------------------------------------------------------------
class YamlAmbiguity:
    """A plain YAML scalar that RuleProof and PyYAML's YAML 1.1 SafeLoader (used by pySigma)
    read differently, such as 010 (octal 8 there), 1_000, 1:30, yes, or 1e3 (a string there).
    Its meaning in a deployed query differs from any single reading here, so every predicate
    using it is reported as unsupported until the rule quotes the value."""
    __slots__ = ("text", "ours", "theirs")

    def __init__(self, text, ours, theirs):
        self.text, self.ours, self.theirs = text, ours, theirs

    def __eq__(self, other):
        return isinstance(other, YamlAmbiguity) and self.text == other.text

    def __hash__(self):
        return hash(("YamlAmbiguity", self.text))

    def __repr__(self):
        return f"YamlAmbiguity({self.text!r})"

    def __str__(self):
        return self.text

    def reason(self):
        return (f"plain YAML scalar {self.text!r} reads as {self.ours!r} here and as {self.theirs!r} "
                "under YAML 1.1, which pySigma deploys; the analysed and deployed rules would differ")


class SpelledDecimal(Decimal):
    """A decimal whose YAML 1.1 reading has the same value and a different spelling (1.50 is
    1.5 there). Comparisons use the value; string matching is ambiguous."""
    yaml11_text = ""


def _yaml11_reading(text):
    tag = yaml.resolver.Resolver().resolve(yaml.ScalarNode, text, (True, False))
    try:
        return yaml.constructor.SafeConstructor().construct_object(yaml.ScalarNode(tag, text), deep=True)
    except (yaml.YAMLError, ValueError, TypeError, OverflowError):
        return text


class _NoAliasLoader(yaml.SafeLoader):
    _constructing_key = False

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            ev = self.peek_event()
            raise yaml.YAMLError(f"YAML aliases are not allowed (line {ev.start_mark.line + 1})")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        keys = set()
        for key_node, _ in node.value:
            self._constructing_key = True
            try:
                key = self.construct_object(key_node, deep=deep)
            finally:
                self._constructing_key = False
            if not isinstance(key, (str, int, bool, type(None))):
                raise yaml.YAMLError("unsupported YAML mapping key")
            if isinstance(key_node, yaml.ScalarNode) and key_node.style is None:
                theirs = _yaml11_reading(key_node.value)
                if type(theirs) is not type(key) or theirs != key:
                    raise yaml.YAMLError(
                        f"plain YAML mapping key {key_node.value!r} reads as {theirs!r} under YAML 1.1, which "
                        f"pySigma uses (line {key_node.start_mark.line + 1}); quote it")
            if key in keys:
                raise yaml.YAMLError(f"duplicate YAML key {key!r} (line {key_node.start_mark.line + 1})")
            keys.add(key)
        return super().construct_mapping(node, deep=deep)


def _yaml_float(loader, node):
    text = loader.construct_scalar(node)
    raw = text.replace("_", "")
    if raw.lower().lstrip("+-") in {".inf", ".nan"}:
        raw = raw.replace(".", "")
    try:
        value = Decimal(raw)
    except InvalidOperation as exc:
        # Preserve supported syntax in other documents and avoid silently rounding this one.
        raise yaml.YAMLError(f"unsupported YAML decimal {raw!r}") from exc
    if loader._constructing_key:
        return value
    theirs = _yaml11_reading(text)
    if type(theirs) is not float or (value.is_finite() and Decimal(repr(theirs)) != value):
        return YamlAmbiguity(text, value, theirs)
    if repr(theirs) != str(value):
        spelled = SpelledDecimal(raw)
        spelled.yaml11_text = repr(theirs)
        return spelled
    return value


_BOOL = "tag:yaml.org,2002:bool"
_FLOAT = "tag:yaml.org,2002:float"
_INT = "tag:yaml.org,2002:int"


def _yaml_int(loader, node):
    text = loader.construct_scalar(node)
    magnitude = text.lstrip("+-")
    base = {"0b": 2, "0o": 8, "0x": 16}.get(magnitude[:2].lower())
    value = int(text, base or 10)
    if loader._constructing_key:
        return value
    theirs = _yaml11_reading(text)
    return value if type(theirs) is int and theirs == value else YamlAmbiguity(text, value, theirs)


def _yaml_bool(loader, node):
    text = loader.construct_scalar(node)
    value = text.lower() == "true"
    if loader._constructing_key:
        return value
    theirs = _yaml11_reading(text)
    return value if theirs is value else YamlAmbiguity(text, value, theirs)


def _yaml_str(loader, node):
    value = loader.construct_scalar(node)
    if node.style is None and not loader._constructing_key:
        theirs = _yaml11_reading(value)
        if not isinstance(theirs, str):
            return YamlAmbiguity(value, value, theirs)
    return value


_NoAliasLoader.yaml_implicit_resolvers = {
    key: [(tag, pattern) for tag, pattern in rules if tag not in (_BOOL, _FLOAT, _INT)]
    for key, rules in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_NoAliasLoader.add_implicit_resolver(_BOOL, re.compile(r"^(?:true|false)$", re.I), "tTfF")
# Decimal integers and decimals never have a leading zero: YAML 1.1 reads 00000429 as the
# string '00000429' and 010 as octal 8, so a leading-zero spelling is never silently a number.
_NoAliasLoader.add_implicit_resolver(_INT, re.compile(
    r"[+-]?(?:0|[1-9][0-9]*|0[bB][01]+|0[oO][0-7]+|0[xX][0-9a-fA-F]+)\Z"), "+-0123456789")
_NoAliasLoader.add_implicit_resolver(_FLOAT, re.compile(
    r"[+-]?(?:(?:0|[1-9][0-9]*)(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z", re.ASCII), "+-0123456789.")
_NoAliasLoader.add_implicit_resolver(_FLOAT, re.compile(r"^[+-]?\.(?:inf|nan)$", re.I), "+-.")
_NoAliasLoader.add_constructor(_FLOAT, _yaml_float)
_NoAliasLoader.add_constructor(_INT, _yaml_int)
_NoAliasLoader.add_constructor(_BOOL, _yaml_bool)
_NoAliasLoader.add_constructor("tag:yaml.org,2002:str", _yaml_str)


class _RuleDumper(yaml.SafeDumper):
    yaml_implicit_resolvers = _NoAliasLoader.yaml_implicit_resolvers


_STANDARD_RESOLVER = yaml.resolver.Resolver()


def _yaml_string(dumper, value):
    tag = yaml.resolver.BaseResolver.DEFAULT_SCALAR_TAG
    node = yaml.ScalarNode
    implicit = (True, False)
    style = "'" if any(resolver.resolve(node, value, implicit) != tag
                       for resolver in (dumper, _STANDARD_RESOLVER)) else None
    return dumper.represent_scalar(tag, value, style=style)


def _decimal_text(value):
    """Positional spelling with a decimal point: str() can give 1E-7, which YAML 1.1 reads as a
    string, so the written rule would reload as an ambiguity instead of the proven number."""
    text = str(value)
    if "E" in text or "e" in text:
        text = format(value, "f")
    return text if "." in text or not text.lstrip("-").isdigit() else text + ".0"


_RuleDumper.add_representer(Decimal, lambda dumper, value: dumper.represent_scalar(_FLOAT, _decimal_text(value)))
_RuleDumper.add_representer(SpelledDecimal, lambda dumper, value: dumper.represent_scalar(_FLOAT, _decimal_text(value)))
# An ambiguous scalar is written back with its original plain spelling so that it reloads
# as the same ambiguity rather than as a silently chosen reading.
_RuleDumper.add_representer(YamlAmbiguity, lambda dumper, value: dumper.represent_scalar(
    dumper.resolve(yaml.ScalarNode, value.text, (True, False)), value.text))
_RuleDumper.add_representer(str, _yaml_string)


def dump_rule(doc, stream=None):
    return yaml.dump(doc, stream, Dumper=_RuleDumper, sort_keys=False, allow_unicode=True)


def dump_rules(docs, stream=None):
    return yaml.dump_all(docs, stream, Dumper=_RuleDumper, sort_keys=False, allow_unicode=True)


def load_yaml_docs(text: str):
    if len(text.encode("utf-8", "replace")) > MAX_RULE_BYTES:
        raise ValueError(f"rule file exceeds {MAX_RULE_BYTES} bytes")
    return list(yaml.load_all(text, Loader=_NoAliasLoader))


# ---------------------------------------------------------------------------
# Atoms
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Atom:
    field: Optional[str]
    kind: str                 # 'str' | 'regex' | 'null' | 'exists' | 'num' | 'unsup'
    payload: Any              # str: (parts, cased); regex: (pattern, ci, dotall); num: (op, value); exists: bool
    text: str                 # human-readable source, e.g. "Image|endswith: \\cmd.exe"
    opaque_identity: Any = dfield(default=None, init=False, repr=False)

    def __post_init__(self):
        if self.kind == "unsup":
            object.__setattr__(self, "opaque_identity", object())

    def __repr__(self):
        return f"<{self.kind} {self.text}>"


_NFA_CACHE: dict = {}


def atom_nfa(a: Atom):
    """Full-match NFA for a 'str' or 'regex' atom (raises Unsupported)."""
    key = (a.kind, a.payload)
    if key in _NFA_CACHE:
        r = _NFA_CACHE[key]
        if isinstance(r, Exception):
            raise r
        return r
    try:
        if a.kind == "str":
            parts, cased = a.payload
            r = build_nfa(parts_to_ast(parts, cased))
        elif a.kind == "regex":
            pat, ci, dotall = a.payload
            anyc = ("rep", ("set", CharSet.any()), 0, None)
            r = build_nfa(("cat", [anyc, parse_regex(pat, ci, dotall), anyc]))   # search semantics
        else:
            raise ValueError(a.kind)
    except Unsupported as e:
        _NFA_CACHE[key] = e
        raise
    _NFA_CACHE[key] = r
    return r


@lru_cache(maxsize=65536)
def _char_node(ch, cased):
    cs = CharSet.of(ch)
    return ("set", cs if cased else cs.casefold_closure())


def parts_to_ast(parts, cased):
    items = []
    for p in parts:
        if p[0] == "c":
            items.append(_char_node(p[1], cased))
        elif p[0] == "*":
            items.append(("rep", ("set", CharSet.any()), 0, None))
        elif p[0] == "?":
            items.append(("set", CharSet.any()))
        elif p[0] == "cls":
            items.append(("set", p[1] if cased else p[1].casefold_closure()))
    return ("cat", items)


# ---------------------------------------------------------------------------
# Sigma string values
# ---------------------------------------------------------------------------
def parse_sigma_string(s: str):
    """Sigma wildcard string -> tuple of parts ('c',ch) | ('*',) | ('?',).
    Backslash escapes '*', '?' and '\\'; before any other char it is a literal backslash."""
    out = []
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\":
            if i + 1 < len(s) and s[i + 1] in "*?\\":
                out.append(("c", s[i + 1]))
                i += 2
                continue
            out.append(("c", "\\"))
        elif c == "*":
            out.append(("*",))
        elif c == "?":
            out.append(("?",))
        else:
            out.append(("c", c))
        i += 1
    return tuple(out)


def escape_sigma_string(text: str) -> str:
    """Minimal Sigma escaping of a literal string: parse_sigma_string(escape(t)) is all-literal
    and spells t. Escapes '*' and '?', and doubles a backslash only where the next character is
    '\\', '*' or '?' (elsewhere a single backslash is already literal, as SigmaHQ writes paths)."""
    out = []
    for i, c in enumerate(text):
        if c in "*?":
            out.append("\\" + c)
        elif c == "\\":
            nxt = text[i + 1] if i + 1 < len(text) else ""
            out.append("\\\\" if nxt in ("\\", "*", "?") else "\\")
        else:
            out.append(c)
    return "".join(out)


def _has_special(parts):
    return any(p[0] != "c" for p in parts)


def _plain(parts):
    return "".join(p[1] for p in parts)


_WINDASH_RX = re.compile(r"\B[-/]\b")
WINDASH_CLASS = CharSet.of("-/–—―")


def _windash(parts):
    """pySigma-compatible windash: within each maximal literal run, a '-' or '/' at a
    non-boundary followed by a word boundary becomes the class {-,/,en,em,horizontal bar}."""
    out, run = [], []
    count = 0

    def flush():
        nonlocal count
        s = "".join(run)
        hits = {m.start() for m in _WINDASH_RX.finditer(s)}
        count += len(hits)
        for j, ch in enumerate(s):
            out.append(("cls", WINDASH_CLASS) if j in hits else ("c", ch))
        run.clear()

    for p in parts:
        if p[0] == "c":
            run.append(p[1])
        else:
            flush()
            out.append(p)
    flush()
    if count > 3:
        raise ValueError("windash expands at most three dashes per value (pySigma rule)")
    return tuple(out)


def _b64_bytes(text, applied):
    data = text.encode("utf-8")
    bom = "﻿".encode("utf-8")
    if "utf16" in applied and data.startswith(bom):
        data = b"\xff\xfe" + data[len(bom):]
    return data


def _encode_utf16(parts, codec, bom):
    out = [("c", "﻿")] if bom else []
    for p in parts:
        if p[0] == "c":
            try:
                enc = p[1].encode(codec).decode("utf-8")
            except UnicodeDecodeError:
                raise ValueError(f"{codec} modifier only for characters encodable as UTF-8 pairs")
            out.extend(("c", ch) for ch in enc)
        elif p[0] in {"*", "?"}:
            out.append(p)
        else:
            raise ValueError("encoding a symbolic character class is not supported")
    return tuple(out)


COMPARE_OPS = {"lt", "lte", "gt", "gte"}
# pySigma 2.x raises SigmaTypeError for these on a number or Boolean ("incompatible to value
# type"), so such a rule never deploys there (and RSigma 0.28 never matches it).
STRING_ONLY_MODIFIERS = frozenset({"contains", "startswith", "endswith", "windash", "base64",
                                   "base64offset", "wide", "utf16le", "utf16be", "utf16", "cased"})
_REGEX_FLAG_ALIASES = {"ignorecase": "i", "dotall": "s", "multiline": "m"}
KNOWN_UNSUP = {"fieldref": "cross-field reference not modelled",
               "expand": "placeholder expansion depends on a pipeline",
               "minute": "timestamp part", "hour": "timestamp part", "day": "timestamp part",
               "week": "timestamp part", "month": "timestamp part", "year": "timestamp part",
               "neq": "inequality needs an explicit backend contract for missing fields"}


def _comparison_bound(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError("comparison requires a finite decimal")
    text = str(value).strip(" \t\n\r\f\v")
    if len(text) > 540 or not _DECIMAL.fullmatch(text):
        raise ValueError("comparison requires a bounded finite decimal")
    try:
        number = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("comparison requires a finite decimal") from exc
    _, digits, exponent = number.as_tuple()
    if len(digits) > 512 or abs(exponent) > 1000:
        raise ValueError("comparison bound exceeds decimal precision or exponent limit")
    return Fraction(number)


def compile_value(fieldname: str, mods: list, value, keytext: str):
    """One Sigma value (scalar) under a modifier chain -> formula (OR of atoms)."""
    text = f"{keytext}: {value!r}"
    chain = [m for m in mods if m != "all"]

    def unsupported(reason):
        return ("atom", Atom(fieldname, "unsup", reason, text))

    for m in mods:
        if m in KNOWN_UNSUP:
            return unsupported(KNOWN_UNSUP[m])
    if len(set(mods)) != len(mods):
        return unsupported("repeated modifier")
    if isinstance(value, YamlAmbiguity):
        return unsupported(value.reason())
    if isinstance(value, SpelledDecimal) and not any(m in COMPARE_OPS for m in chain):
        return unsupported(f"plain YAML decimal {str(value)!r} is spelled {value.yaml11_text!r} "
                           "under YAML 1.1, which pySigma deploys; quote it for string matching")
    if value is None:
        if chain:
            return unsupported("modifiers on null are not modelled")
        return ("atom", Atom(fieldname, "null", None, text))
    if "exists" in mods:
        if chain != ["exists"] or not isinstance(value, bool):
            return unsupported("exists requires an unmodified boolean")
        return ("atom", Atom(fieldname, "exists", value, text))
    if any(m in COMPARE_OPS for m in chain):
        if len(chain) != 1:
            return unsupported("numeric comparison cannot be combined with another value modifier")
        if isinstance(value, str):
            # pySigma 2.x raises SigmaTypeError for a comparison on a string value, so the rule
            # never deploys there; an exact reading would describe a rule nobody runs.
            return unsupported(f"{chain[0]} on a quoted string (pySigma rejects it; write the number unquoted)")
        try:
            return ("atom", Atom(fieldname, "num", (chain[0], _comparison_bound(value)), text))
        except ValueError as exc:
            return unsupported(str(exc))
    if not isinstance(value, str):
        bad = next((m for m in chain if m in STRING_ONLY_MODIFIERS), None)
        if bad is not None:
            return unsupported(f"{bad} on a non-string value (pySigma rejects it; quote the value)")
    if "re" in mods:
        if chain[0] != "re" or not isinstance(value, str):
            return unsupported("re must be the first value modifier on a string")
        # pySigma accepts the long spellings of the regex flags as the same modifier classes.
        rest = [_REGEX_FLAG_ALIASES.get(m, m) for m in chain[1:]]
        if len(set(rest)) != len(rest):
            return unsupported("repeated regex flag")
        ci = "i" in rest
        dotall = "s" in rest
        bad = [m for m in rest if m not in ("i", "s", "m")]
        if bad:
            return ("atom", Atom(fieldname, "unsup", f"modifier {bad[0]} after re", text))
        if "m" in rest:
            return ("atom", Atom(fieldname, "unsup", "multiline regex flag not modelled", text))
        try:
            re.compile(value, re.ASCII | (re.I if ci else 0) | (re.S if dotall else 0))
        except (re.error, OverflowError, RecursionError, ValueError) as e:
            return unsupported(f"invalid or oversized regex: {e}")
        a = Atom(fieldname, "regex", (value, ci, dotall), text)
        try:
            atom_nfa(a)
        except (Unsupported, RecursionError) as e:
            return unsupported(f"regex: {e}")
        return ("atom", a)
    if "cidr" in mods:
        if chain != ["cidr"] or not isinstance(value, str):
            return unsupported("cidr requires an unmodified network string")
        try:
            net = ipaddress.ip_network(str(value), strict=False)
        except ValueError:
            return ("atom", Atom(fieldname, "unsup", "invalid cidr", text))
        if net.version != 4:
            return ("atom", Atom(fieldname, "unsup", "IPv6 cidr not modelled (many textual forms)", text))
        pat = ipv4_cidr_regex(net)
        return ("atom", Atom(fieldname, "regex", (r"\A(?:" + pat + r")\Z", False, False), text))
    # ----- string path -----
    if isinstance(value, bool):
        s = "true" if value else "false"
    elif isinstance(value, (str, int, float, Decimal)):
        if not isinstance(value, str) and not _DECIMAL.fullmatch(str(value)):
            return unsupported("non-finite scalar")
        s = str(value)
    else:
        return unsupported("unsupported scalar type")
    alts = [parse_sigma_string(s)]
    cased = False
    applied = []
    for m in mods:
        if m in ("all",):
            continue
        if m == "cased":
            cased = True
        elif m == "contains":
            alts = [p if (p[:1] == (("*",),) and p[-1:] == (("*",),)) else
                    ((("*",),) if p[:1] != (("*",),) else ()) + p + ((("*",),) if p[-1:] != (("*",),) else ())
                    for p in alts]
        elif m == "startswith":
            alts = [p if p[-1:] == (("*",),) else p + (("*",),) for p in alts]
        elif m == "endswith":
            alts = [p if p[:1] == (("*",),) else (("*",),) + p for p in alts]
        elif m == "windash":
            try:
                alts = [_windash(p) for p in alts]
            except ValueError as e:
                return ("atom", Atom(fieldname, "unsup", str(e), text))
        elif m in ("wide", "utf16le", "utf16be", "utf16"):
            codec = "utf-16be" if m == "utf16be" else "utf-16le"
            try:
                alts = [_encode_utf16(p, codec, m == "utf16") for p in alts]
            except ValueError as exc:
                return unsupported(str(exc))
        elif m in ("base64", "base64offset"):
            new = []
            for p in alts:
                if _has_special(p):
                    return ("atom", Atom(fieldname, "unsup", "base64 of a wildcard value is invalid", text))
                data = _b64_bytes(_plain(p), applied)
                if m == "base64":
                    new.append(tuple(("c", c) for c in base64.b64encode(data).decode()))
                else:
                    starts, ends = (0, 2, 3), (None, -3, -2)
                    for i in range(3):
                        enc = base64.b64encode(i * b" " + data)[starts[i]:ends[(len(data) + i) % 3]].decode()
                        new.append(tuple(("c", c) for c in enc))
            alts = new
        else:
            return ("atom", Atom(fieldname, "unsup", f"unknown modifier {m}", text))
        applied.append(m)
    return Or(*[("atom", Atom(fieldname, "str", (p, cased), text)) for p in dict.fromkeys(alts)])


def _fixed_width_range(a: str, b: str) -> str:
    """Regex for the decimal strings of one width from a to b inclusive (a <= b)."""
    if a == b:
        return a
    if len(a) == 1:
        return f"[{a}-{b}]"
    if a[0] == b[0]:
        return a[0] + _fixed_width_range(a[1:], b[1:])
    width = len(a) - 1
    parts = [a[0] + _fixed_width_range(a[1:], "9" * width)]
    if int(a[0]) + 1 <= int(b[0]) - 1:
        parts.append(_fixed_width_range(str(int(a[0]) + 1), str(int(b[0]) - 1)) + "[0-9]" * width)
    parts.append(b[0] + _fixed_width_range("0" * width, b[1:]))
    return "(?:" + "|".join(parts) + ")"


def _octet_range(lo, hi):
    """Regex for the canonical decimal spellings (no leading zeros) of lo..hi."""
    parts = []
    for width, (first, last) in enumerate(((0, 9), (10, 99), (100, 999)), 1):
        a, b = max(lo, first), min(hi, last)
        if a <= b:
            parts.append(_fixed_width_range(str(a), str(b)))
    return "(?:" + "|".join(parts) + ")"


def ipv4_cidr_regex(net):
    """Canonical dotted-decimal IPv4 addresses inside `net` (no leading zeros)."""
    base = int(net.network_address)
    plen = net.prefixlen
    octs = [(base >> (24 - 8 * i)) & 255 for i in range(4)]
    out = []
    for i in range(4):
        bits_fixed = max(0, min(8, plen - 8 * i))
        if bits_fixed == 8:
            out.append(str(octs[i]))
        elif bits_fixed == 0:
            out.append(_octet_range(0, 255))
        else:
            mask = (0xFF << (8 - bits_fixed)) & 0xFF
            lo = octs[i] & mask
            out.append(_octet_range(lo, lo + (0xFF >> bits_fixed)))
    return r"\.".join(out)


def _utext(key, value):
    return f"{key}: {value!r}"


def compile_item(key, value):
    """Detection map item 'field|mods: value(s)' -> formula."""
    if not isinstance(key, str):
        return ("atom", Atom(KEYWORD_FIELD, "unsup", "invalid detection map key", _utext(key, value)))
    fieldname, *mods = key.split("|")
    if any(m != m.strip().lower() for m in mods):
        return ("atom", Atom(fieldname or KEYWORD_FIELD, "unsup",
                             "modifier not in canonical lower case (pySigma rejects it)", _utext(key, value)))
    if fieldname == "":
        return ("atom", Atom(KEYWORD_FIELD, "unsup", "field-less map key with modifiers", _utext(key, value)))
    if "all" in mods and not isinstance(value, list):
        return ("atom", Atom(fieldname, "unsup", "all requires a value list", _utext(key, value)))
    vals = value if isinstance(value, list) else [value]
    if len(vals) > MAX_VALUES_PER_ITEM:
        return ("atom", Atom(fieldname, "unsup", "too many values", _utext(key, value)))
    if not vals:
        return ("atom", Atom(fieldname, "unsup", "empty value list", _utext(key, value)))
    subs = []
    for v in vals:
        if isinstance(v, (dict, list)):
            subs.append(("atom", Atom(fieldname, "unsup", "nested value", _utext(key, v))))
        else:
            subs.append(compile_value(fieldname, mods, v, key))
    return And(*subs) if "all" in mods else Or(*subs)


def compile_keyword(v):
    if not isinstance(v, str):
        return ("atom", Atom(KEYWORD_FIELD, "unsup", "keyword requires a string", repr(v)))
    s = v
    p = parse_sigma_string(s)
    star = (("*",),)
    p = (star if p[:1] != star else ()) + p + (star if p[-1:] != star else ())
    return ("atom", Atom(KEYWORD_FIELD, "keyword", (p, False), f"keyword: {s!r}"))


def compile_search(value):
    if isinstance(value, dict):
        return And(*[compile_item(k, v) for k, v in value.items()]) if value else _empty_search()
    if isinstance(value, list):
        subs = []
        for el in value:
            if isinstance(el, dict):
                subs.append(compile_search(el))
            elif isinstance(el, list):
                subs.append(("atom", Atom(KEYWORD_FIELD, "unsup", "nested list", _utext("list", el))))
            else:
                subs.append(compile_keyword(el))
        return Or(*subs) if subs else _empty_search()
    return ("atom", Atom(KEYWORD_FIELD, "unsup", "search identifier requires a map or list", repr(value)))


def _empty_search():
    return ("atom", Atom(KEYWORD_FIELD, "unsup", "empty search identifier", "empty search"))


# ---------------------------------------------------------------------------
# Condition language
# ---------------------------------------------------------------------------
class ConditionError(Exception):
    pass


_TOK = re.compile(r"\(|\)|[^\s()]+")


_KEYWORDS = {"and", "or", "not", "of", "all", "any", "them"}
_PYSIGMA_IDENTIFIER = re.compile(r"[A-Za-z0-9_-]+")


def parse_condition(cond: str):
    """Sigma condition -> AST over identifiers: ('id',n) ('not',x) ('and',[..]) ('or',[..])
    ('of', k, pattern) with k = 'all' | int. Precedence: not > and > or."""
    if "|" in cond:
        raise ConditionError("aggregation / pipe expressions are not supported")
    toks = _TOK.findall(cond)
    pos = 0
    for token in toks:
        if token.lower() in _KEYWORDS and token != token.lower():
            raise ConditionError(f"condition keyword {token!r} must be lower case "
                                 "(Sigma specification; pySigma rejects it)")

    def peek():
        return toks[pos].lower() if pos < len(toks) else None

    def take():
        nonlocal pos
        t = toks[pos]
        pos += 1
        return t

    def orx():
        xs = [andx()]
        while peek() == "or":
            take()
            xs.append(andx())
        return xs[0] if len(xs) == 1 else ("or", xs)

    def andx():
        xs = [notx()]
        while peek() == "and":
            take()
            xs.append(notx())
        return xs[0] if len(xs) == 1 else ("and", xs)

    def notx():
        negated = False
        while peek() == "not":
            take()
            negated = not negated
        node = atom()
        if negated:
            return node[1] if node[0] == "not" else ("not", node)
        return node

    def atom():
        t = peek()
        if t is None:
            raise ConditionError("unexpected end of condition")
        if t == "(":
            take()
            x = orx()
            if peek() != ")":
                raise ConditionError("missing ')'")
            take()
            return x
        if t in ("and", "or", ")"):
            raise ConditionError(f"unexpected '{t}'")
        if pos + 1 < len(toks) and toks[pos + 1].lower() == "of":
            k = take().lower()
            take()
            if pos >= len(toks):
                raise ConditionError("missing pattern after 'of'")
            pat = take()
            if k in ("all",):
                kk = "all"
            elif k in ("any",):
                kk = 1
            elif k == "1":
                kk = 1
            elif k.isascii() and k.isdecimal():
                raise ConditionError(f"'{k} of' is outside the Sigma specification, which defines "
                                     "'1 of' and 'all of' (pySigma also accepts 'any of')")
            else:
                raise ConditionError(f"bad quantifier {k}")
            return ("of", kk, pat)
        name = take()
        if not _PYSIGMA_IDENTIFIER.fullmatch(name):
            raise ConditionError(f"condition reference {name!r} is outside pySigma's identifier grammar "
                                 "(letters, digits, '_' and '-'); reach it through a pattern or rename it")
        return ("id", name)

    tree = orx()
    if pos != len(toks):
        raise ConditionError(f"trailing tokens: {' '.join(toks[pos:])}")
    return tree


def resolve_of(pattern, ids):
    if pattern.lower() == "them":
        return [i for i in ids if not i.startswith("_")]
    if any(c in pattern for c in "?[]()"):
        raise ConditionError("only '*' wildcard is supported in identifier patterns")
    glob = re.compile(re.escape(pattern).replace(r"\*", ".*"))
    return [i for i in ids if glob.fullmatch(i) and (pattern.startswith("_") or not i.startswith("_"))]


def expand_condition(ast, ids):
    """Replace 'of' quantifiers by and/or over concrete identifiers."""
    k = ast[0]
    if k == "id":
        if ast[1] not in ids:
            raise ConditionError(f"unknown identifier {ast[1]}")
        return ast
    if k == "not":
        return ("not", expand_condition(ast[1], ids))
    if k in ("and", "or"):
        return (k, [expand_condition(x, ids) for x in ast[1]])
    if k == "of":
        matched = resolve_of(ast[2], ids)
        if not matched:
            raise ConditionError(f"'{ast[2]}' matches no identifier")
        if ast[1] == "all":
            return ("and", [("id", m) for m in matched]) if len(matched) > 1 else ("id", matched[0])
        n = ast[1]
        if n == 1:
            return ("or", [("id", m) for m in matched]) if len(matched) > 1 else ("id", matched[0])
        if n > len(matched):
            return ("false",)
        combos = list(itertools.islice(itertools.combinations(matched, n), MAX_N_OF_COMBINATIONS + 1))
        if len(combos) > MAX_N_OF_COMBINATIONS:
            raise ConditionError("N of: too many combinations")
        return ("or", [("and", [("id", m) for m in c]) for c in combos])
    raise ConditionError(k)


def cond_to_formula(ast, idf):
    k = ast[0]
    if k == "id":
        return idf[ast[1]]
    if k == "false":
        return FALSE
    if k == "true":
        return TRUE
    if k == "not":
        return Not(cond_to_formula(ast[1], idf))
    sub = [cond_to_formula(x, idf) for x in ast[1]]
    return And(*sub) if k == "and" else Or(*sub)


# ---------------------------------------------------------------------------
# Rule
# ---------------------------------------------------------------------------
# The Sigma specification describes `definition` as free text for the analyst, and pySigma
# matches log sources (processing pipelines, backends) on category, product and service only.
# Two declarations that differ only in `definition` therefore select the same events. Every
# other key, including custom ones, is kept: a pipeline or backend could select on it.
NON_SEMANTIC_LOGSOURCE_KEYS = frozenset({"definition"})
LOGSOURCE_MATCH_KEYS = frozenset({"category", "product", "service"})


def logsource_scope(logsource):
    """The part of a logsource declaration that decides which events a rule is applied to."""
    if not isinstance(logsource, dict):
        return logsource
    return {k: v for k, v in logsource.items() if k not in NON_SEMANTIC_LOGSOURCE_KEYS}


@dataclass
class Rule:
    path: str
    doc: dict
    title: str = ""
    rid: str = ""
    logsource: dict = dfield(default_factory=dict)
    ids: dict = dfield(default_factory=dict)            # search identifier -> formula
    cond_ast: Optional[tuple] = None                    # expanded condition over identifiers
    formula: Any = None
    error: Optional[str] = None

    @property
    def ok(self):
        return self.error is None

    @property
    def scope(self):
        return logsource_scope(self.logsource)


def compile_rule(doc: dict, path: str = "<memory>") -> Rule:
    if not isinstance(doc, dict):
        return Rule(path=path, doc={}, error="rule document must be a mapping")
    try:
        doc = copy.deepcopy(doc)
    except RecursionError:
        return Rule(path=path, doc={}, error="rule document exceeds recursion limit")
    r = Rule(path=path, doc=doc, title=str(doc.get("title", "")), rid=str(doc.get("id", "")),
             logsource=doc.get("logsource", {}))
    if "correlation" in doc:
        r.error = "correlation rules are not supported"
        return r
    if "filter" in doc:
        r.error = "external Sigma filters are not supported"
        return r
    det = doc.get("detection")
    if not isinstance(det, dict):
        r.error = "no detection section"
        return r
    try:
        # pySigma matches log sources on category/product/service only; other keys are custom
        # attributes (e.g. a `references:` list) and may hold any YAML value. They still take part
        # in the scope comparison (by equality), which can only make a verdict undetermined.
        if not isinstance(r.logsource, dict) or any(
                not isinstance(key, str) or (key in LOGSOURCE_MATCH_KEYS and not isinstance(value, str))
                for key, value in r.logsource.items()):
            raise ConditionError("invalid logsource")
        if "timeframe" in det:
            raise ConditionError("timeframe semantics are not supported")
        for k in det:
            if isinstance(k, str) and "|" in k and re.fullmatch(r"[\w.-]+(\|[\w]+)+", k):
                raise ConditionError(f"search identifier {k!r} carries a modifier; modifiers belong on field "
                                     "names. pySigma accepts this name and ignores the modifier, so the deployed "
                                     "rule compares the values exactly")
            if not isinstance(k, str) or not re.fullmatch(r"[^\s|]+", k):
                raise ConditionError(f"invalid search identifier {k!r}")
        r.ids = {k: compile_search(v) for k, v in det.items() if k != "condition"}
        cond = det.get("condition")
        conds = cond if isinstance(cond, list) else [cond]
        if not conds or any(not isinstance(c, str) for c in conds):
            raise ConditionError("missing or non-string condition")
        asts = [expand_condition(parse_condition(c), r.ids) for c in conds]
        r.cond_ast = asts[0] if len(asts) == 1 else ("or", asts)
        r.formula = cond_to_formula(r.cond_ast, r.ids)
    except ConditionError as e:
        r.error = f"condition: {e}"
    except (ValueError, TypeError, RecursionError, OverflowError) as e:
        r.error = f"value: {e}"
    return r


def _deep_update(dest, src):
    """pySigma's deep_dict_update: nested mappings merge, every other value of src replaces."""
    for key, value in src.items():
        if isinstance(value, dict):
            dest[key] = _deep_update(dest.get(key, {}), value)
        else:
            dest[key] = value
    return dest


def expand_collection(docs):
    """Expand collection actions; a malformed collection raises ValueError."""
    try:
        return _expand_collection(docs)
    except (TypeError, AttributeError) as exc:
        raise ValueError(f"malformed rule collection: {exc}") from exc


def _expand_collection(docs):
    """Apply Sigma collection actions (global, reset, repeat) as pySigma's SigmaCollection does.

    A global document is merged into every following rule, and its values win on conflicts;
    repeat merges the document into the previous one. Each produced rule is a snapshot taken
    when it is produced, as pySigma parses it at that point. Files without actions are returned
    unchanged."""
    docs = [doc for doc in docs if doc is not None]
    if not any(isinstance(doc, dict) and "action" in doc for doc in docs):
        return docs
    docs = copy.deepcopy(docs)
    out, previous, template = [], {}, {}
    for number, doc in enumerate(docs, 1):
        if not isinstance(doc, dict):
            out.append(doc)
            continue
        action = doc.get("action")
        if action is None:
            if "correlation" in doc or "filter" in doc:
                out.append(doc)
            else:
                out.append(copy.deepcopy(_deep_update(doc, template)))
                previous = doc
        elif action == "global":
            del doc["action"]
            template = previous = doc
        elif action == "reset":
            template = {}
        elif action == "repeat":
            previous = _deep_update(previous, doc)
            produced = copy.deepcopy(previous)
            produced.pop("action", None)
            out.append(produced)
        else:
            raise ValueError(f"unknown Sigma collection action {action!r} in document {number}")
    return out


def load_rules(path: str):
    """All Sigma rules in a YAML file (multi-document files and collections supported)."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(MAX_RULE_BYTES + 1)
        if len(raw) > MAX_RULE_BYTES:
            raise ValueError(f"rule file exceeds {MAX_RULE_BYTES} bytes")
        text = raw.decode("utf-8")
        docs = load_yaml_docs(text)
    except OSError as e:
        # An unreadable input is an undetermined result for this file, not an aborted run.
        return [Rule(path=path, doc={}, error=f"cannot read file: {e.strerror or type(e).__name__}")]
    except yaml.MarkedYAMLError as e:
        # The problem and position only: PyYAML's message quotes the source line, which must not
        # copy file content into reports.
        where = f" at line {e.problem_mark.line + 1}, column {e.problem_mark.column + 1}" if e.problem_mark else ""
        return [Rule(path=path, doc={}, error=f"yaml: {e.problem or e.context or 'invalid YAML'}{where}")]
    except (yaml.YAMLError, ValueError, RecursionError, OverflowError) as e:
        rr = Rule(path=path, doc={}, error=f"yaml: {e}")
        return [rr]
    try:
        docs = expand_collection(docs)
    except (ValueError, TypeError, AttributeError, RecursionError) as e:
        return [Rule(path=path, doc={}, error=f"invalid rule collection: {e}")]
    try:
        rules = [compile_rule(d, path) for d in docs if d is not None]
    except (TypeError, AttributeError, KeyError, ValueError, RecursionError) as e:
        return [Rule(path=path, doc={}, error=f"invalid rule document: {e}")]
    return rules or [Rule(path=path, doc={}, error="no rule document")]
