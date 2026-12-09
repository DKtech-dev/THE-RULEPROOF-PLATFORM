"""Independent YAML layer (ruamel.yaml event stream, own scalar typing).

ruamel.yaml is used only as a *parser* (events).  Plain-scalar typing is done here,
following semantics.md: values are read as PyYAML's YAML 1.1 SafeLoader would read them,
and any plain scalar whose reading is not an obvious string / decimal integer / true|false /
plain decimal / null is kept as an `Ambiguous` marker; every predicate using it is
unsupported.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from ruamel.yaml import YAML
from ruamel.yaml import events as ev

from .errors import Unsupported, malformed

MAX_BYTES = 1_000_000


@dataclass(frozen=True)
class YInt:
    value: int
    text: str


@dataclass(frozen=True)
class YBool:
    value: bool


@dataclass(frozen=True)
class YDec:
    """A plain decimal with a point, e.g. 1.5.  `value` is the exact decimal of the spelling."""
    text: str
    value: Decimal


@dataclass(frozen=True)
class Ambiguous:
    text: str
    reason: str


# --- PyYAML 1.1 implicit resolvers (SafeLoader), transcribed from the YAML 1.1 type specs ---
_Y11_BOOL = re.compile(r"(?:yes|Yes|YES|no|No|NO|true|True|TRUE|false|False|FALSE|on|On|ON|off|Off|OFF)\Z")
_Y11_FLOAT = re.compile(
    r"(?:[-+]?(?:[0-9][0-9_]*)\.[0-9_]*(?:[eE][-+][0-9]+)?"
    r"|\.[0-9][0-9_]*(?:[eE][-+][0-9]+)?"
    r"|[-+]?[0-9][0-9_]*(?::[0-5]?[0-9])+\.[0-9_]*"
    r"|[-+]?\.(?:inf|Inf|INF)"
    r"|\.(?:nan|NaN|NAN))\Z")
_Y11_INT = re.compile(
    r"(?:[-+]?0b[0-1_]+"
    r"|[-+]?0[0-7_]+"
    r"|[-+]?(?:0|[1-9][0-9_]*)"
    r"|[-+]?0x[0-9a-fA-F_]+"
    r"|[-+]?[1-9][0-9_]*(?::[0-5]?[0-9])+)\Z")
_Y11_NULL = re.compile(r"(?:~|null|Null|NULL|)\Z")
_Y11_TIMESTAMP = re.compile(
    r"(?:[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]"
    r"|[0-9][0-9][0-9][0-9]-[0-9][0-9]?-[0-9][0-9]?"
    r"(?:[Tt]|[ \t]+)[0-9][0-9]?:[0-9][0-9]:[0-9][0-9](?:\.[0-9]*)?"
    r"(?:[ \t]*(?:Z|[-+][0-9][0-9]?(?::[0-9][0-9])?))?)\Z")
# PyYAML only tries a resolver if the first character is in its trigger set.
_FIRST = {
    "bool": set("yYnNtTfFoO"),
    "float": set("-+0123456789."),
    "int": set("-+0123456789"),
    "merge": set("<"),
    "null": set("~nN"),
    "timestamp": set("0123456789"),
    "value": set("="),
}
# YAML 1.2 core schema (what a 1.2 reader would see)
_Y12_NUM = re.compile(
    r"(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+"
    r"|[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?"
    r"|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))\Z")
_Y12_OTHER = re.compile(r"(?:true|True|TRUE|false|False|FALSE|null|Null|NULL|~)\Z")

_DEC_INT = re.compile(r"-?(?:0|[1-9][0-9]*)\Z")
_DEC_FRAC = re.compile(r"-?(?:0|[1-9][0-9]*)\.[0-9]+\Z")


def classify_plain(text: str):
    """Type of a plain scalar: str | None | YInt | YBool | YDec | Ambiguous."""
    first = text[:1]

    def trig(kind):
        return first == "" and kind == "null" or first in _FIRST[kind]

    if trig("bool") and _Y11_BOOL.match(text):
        if text in ("true", "false"):
            return YBool(text == "true")
        return Ambiguous(text, "YAML 1.1 boolean other than true/false")
    if trig("float") and _Y11_FLOAT.match(text):
        if _DEC_FRAC.match(text):
            d = Decimal(text)
            # YAML 1.1 reads a binary float; pySigma uses that float.
            if Decimal(repr(float(text))) != d:
                return Ambiguous(text, "YAML 1.1 float rounds this decimal to a different value")
            return YDec(text, d)
        return Ambiguous(text, "YAML 1.1 float spelling outside the plain-decimal fragment")
    if trig("int") and _Y11_INT.match(text):
        if _DEC_INT.match(text) and text != "-0":
            return YInt(int(text), text)
        return Ambiguous(text, "YAML 1.1 integer spelling (sign/base/underscore/sexagesimal)")
    if text == "<<":
        return Ambiguous(text, "YAML merge key")
    if trig("null") and _Y11_NULL.match(text):
        return None
    if trig("timestamp") and _Y11_TIMESTAMP.match(text):
        return Ambiguous(text, "YAML 1.1 timestamp")
    if text == "=":
        return Ambiguous(text, "YAML 1.1 value key")
    # YAML 1.1 reads a string.
    if _Y12_NUM.match(text) or _Y12_OTHER.match(text):
        if text.isdigit() and text.isascii():
            # Leading-zero digit spellings such as 00000429: string, per semantics.md.
            return text
        return Ambiguous(text, "YAML 1.1 string that YAML 1.2 reads as a non-string")
    return text


def load_yaml_text(text: str):
    """Parse a single-document YAML text into dict/list/scalars (see classify_plain)."""
    try:
        events = list(YAML(typ="safe", pure=True).parse(text))
    except Exception as e:  # ruamel parse errors
        raise malformed(f"YAML parse error: {type(e).__name__}: {e}".splitlines()[0])
    docs = sum(1 for e in events if isinstance(e, ev.DocumentStartEvent))
    if docs == 0:
        raise malformed("empty YAML stream")
    if docs > 1:
        raise Unsupported("multi-document YAML (rule collection) is not supported")

    pos = 0

    def nxt():
        nonlocal pos
        e = events[pos]
        pos += 1
        return e

    def node(e):
        if isinstance(e, ev.AliasEvent):
            raise malformed("YAML aliases are rejected")
        if getattr(e, "anchor", None) is not None:
            raise malformed("YAML anchors are rejected")
        tag = getattr(e, "tag", None)
        if tag is not None and tag != "!":
            raise Unsupported(f"explicit YAML tag {tag!r}")
        if isinstance(e, ev.ScalarEvent):
            plain = e.style is None and e.implicit[0]
            if tag == "!":
                plain = False
            return classify_plain(e.value) if plain else e.value
        if isinstance(e, ev.SequenceStartEvent):
            out = []
            while True:
                c = nxt()
                if isinstance(c, ev.SequenceEndEvent):
                    return out
                out.append(node(c))
        if isinstance(e, ev.MappingStartEvent):
            out = {}
            while True:
                c = nxt()
                if isinstance(c, ev.MappingEndEvent):
                    return out
                k = node(c)
                v = node(nxt())
                if not isinstance(k, str):
                    raise Unsupported(f"non-string mapping key {k!r}")
                if k in out:
                    raise malformed(f"duplicate mapping key {k!r}")
                out[k] = v
        raise malformed(f"unexpected YAML event {type(e).__name__}")

    while not isinstance(events[pos], ev.DocumentStartEvent):
        pos += 1
    pos += 1
    root = node(nxt())
    return root


def load_yaml_file(path: str):
    with open(path, "rb") as f:
        data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise malformed("rule file exceeds 1,000,000 bytes")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as e:
        raise malformed(f"rule file is not UTF-8: {e}")
    return load_yaml_text(text)
