"""Translation of RuleProof-emitted regular expressions into a dialect shared by Python `re`
(with ``re.ASCII``, RuleProof's documented reference dialect), Google RE2 (pySigma's validator
and the engine of KQL ``matches regex``) and PCRE2 (Splunk), with translation validation
(RULEPROOF INFINITY, gate G17).

The hardening emitter (`obf_repair`) writes Python-only syntax: ``\\uXXXX``, ``\\UXXXXXXXX``,
the anchors ``\\A`` and ``\\Z``, and shorthand classes whose meaning differs between engines
(Python's ``\\s`` is Unicode unless ``re.ASCII``; RE2's ``\\s`` omits ``\\v``). RE2 rejects
``\\u``, so pySigma 2.x refuses to load the hardened rules. `portable(p)` rewrites:

- a character escape into the character itself, ``\\xHH`` for ASCII control characters and
  space, or a backslash before ASCII punctuation;
- ``\\d \\D \\w \\W \\s \\S`` into explicit ranges computed from RuleProof's own character sets
  (so the translation means exactly what RuleProof means), with surrogate code points left
  out (a UTF-8 pattern cannot contain them, and UTF-8 event text never does);
- a leading ``\\A[\\s\\S]*`` and a trailing ``[\\s\\S]*\\Z`` are dropped, since Sigma ``|re``
  already has search semantics; a remaining ``\\A`` becomes ``^``.

A remaining ``\\Z`` has no portable equivalent: Python's and PCRE's ``$`` also match before a
final newline and RE2's ``\\z`` is not Python. With ``dollar=True`` it becomes ``$``, which is
exact only on command lines that do not end in a newline (the trimmed domain).

Everything else that would pass through unchanged is either whitelisted (literals, escaped
ASCII punctuation, classes, ``(?:``, ``|``, ``? * +``, ``{m}``, ``{m,}``, ``{m,n}``) or refused
with `NotPortable`: ``$``, ``\\v``, inline flags and other ``(?`` groups, malformed braces,
backreferences and unknown escapes. This matters because `validate` compares RuleProof's
readings of p and q: it cannot see an engine reading q differently from RuleProof (internal
review R3-1: ``abc$``, ``a\\vb``, ``(?i)k`` and ``x{,2}`` were all "validated" by an earlier
version, and RE2 or PCRE2 read each of them differently).

`validate(p, q, domain)` decides L(p) = L(q) under RuleProof's regex semantics (search
semantics, exact anchors) restricted to surrogate-free strings (and, for ``"trimmed"``, to
trimmed command lines) with two automaton inclusions. A translation is used only if it
validates.
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

from . import sfa
from .charset import CharSet
from .regex import DIGIT, SPACE, WORD, build_nfa, parse_regex

ANY = ("rep", ("set", CharSet.any()), 0, None)
SURR = (0xD800, 0xDFFF)
SHORT = {"d": DIGIT, "D": DIGIT.complement(), "w": WORD, "W": WORD.complement(),
         "s": SPACE, "S": SPACE.complement()}


class NotPortable(ValueError):
    pass


_QUANT = re.compile(r"\{[0-9]+(,[0-9]*)?\}")


def _char(cp: int) -> str:
    if SURR[0] <= cp <= SURR[1]:
        raise NotPortable(f"surrogate U+{cp:04X}")
    c = chr(cp)
    if cp < 0x80:
        if c.isalnum() or c == "_":
            return c
        if cp <= 0x20 or cp == 0x7F:
            return f"\\x{cp:02x}"
        return "\\" + c
    return c


def _ranges(cs: CharSet) -> str:
    """Class body for cs without surrogates."""
    out = []
    for lo, hi in cs.iv:
        for a, b in ((lo, min(hi, SURR[0] - 1)), (max(lo, SURR[1] + 1), hi)):
            if a > b:
                continue
            out.append(_char(a) if a == b else f"{_char(a)}-{_char(b)}")
    return "".join(out)


def portable(p: str, dollar: bool = False) -> str:
    out = []
    i = 0
    n = len(p)
    in_class = False
    class_start = False
    while i < n:
        c = p[i]
        if c == "\\":
            if i + 1 >= n:
                raise NotPortable("trailing backslash")
            d = p[i + 1]
            if d in "uUx":
                w = {"u": 4, "U": 8, "x": 2}[d]
                digits = p[i + 2:i + 2 + w]
                if len(digits) != w or any(h not in "0123456789abcdefABCDEF" for h in digits):
                    raise NotPortable(f"malformed \\{d} escape")
                out.append(_char(int(digits, 16)))
                i += 2 + w
            elif d in SHORT:
                body = _ranges(SHORT[d])
                out.append(body if in_class else f"[{body}]")
                i += 2
            elif d == "A":
                if in_class:
                    raise NotPortable("\\A in a class")
                out.append("^")
                i += 2
            elif d == "Z":
                if not dollar or in_class:
                    raise NotPortable("\\Z (no portable end-of-text anchor)")
                out.append("$")
                i += 2
            elif d in "bBzGpPNkv" or d.isdigit():
                # \v: PCRE2 reads it as a vertical-space class; \0: octal forms differ
                raise NotPortable(f"escape \\{d}")
            elif d.isalnum():
                # any other letter escape (\t, \n, \f, \r, \a, \e ...) is written as \xHH;
                # an unknown one is refused rather than passed through
                ctl = {"t": 9, "n": 10, "f": 12, "r": 13}
                if d not in ctl:
                    raise NotPortable(f"escape \\{d}")
                out.append(_char(ctl[d]))
                i += 2
            else:
                out.append(p[i:i + 2])
                i += 2
            class_start = False
            continue
        if in_class:
            if c == "]" and not class_start:
                in_class = False
            elif c == "^" and class_start:
                out.append(c)
                i += 1
                continue
            class_start = False
            # '[' followed by '.', ':' or '=' is POSIX class/collating syntax in PCRE2 (an
            # error or a named class there, a literal in Python and RE2); '&', '~', '|' doubled
            # are reserved set operators in Python's re. Escaping these literals is read the
            # same way by all three engines.
            out.append("\\" + c if c in "[.:=&~|" else c)
            i += 1
            continue
        # outside classes only a whitelisted syntax passes through unchanged (validate compares
        # RuleProof's readings of p and q and cannot see an engine reading q differently):
        if c == "$":
            raise NotPortable("$ (matches before a final newline in Python and PCRE, not RE2)")
        if c == "(" and p.startswith("(?", i) and not p.startswith("(?:", i):
            raise NotPortable("inline group syntax (flags, lookaround, named groups)")
        if c == "{":
            m = _QUANT.match(p, i)
            if not m:
                raise NotPortable("brace that is not a {m}, {m,} or {m,n} quantifier")
            out.append(m.group(0))
            i = m.end()
            continue
        if c == "}":
            raise NotPortable("unmatched }")
        if c == "[":
            in_class = True
            class_start = True
        out.append(c)
        i += 1
    return "".join(out)


def strip_search_padding(p: str) -> str:
    pre, suf = r"\A[\s\S]*", r"[\s\S]*\Z"
    if p.startswith(pre):
        p = p[len(pre):]
    if p.endswith(suf) and not p.endswith("\\" + suf):
        p = p[:-len(suf)]
    return p


def translate(p: str, dollar: bool = False) -> str:
    return portable(strip_search_padding(p), dollar)


def _lang(p: str):
    return sfa.compact(sfa.from_rp_nfa(build_nfa(("cat", [ANY, parse_regex(p), ANY]))))


def surrogate_free() -> sfa.SNFA:
    return sfa.any_string(sfa.cs_minus(sfa.ANY, CharSet([SURR])))


def validate(p: str, q: str, domain: Optional[str] = None) -> Tuple[Optional[bool], Optional[str]]:
    """(True, None) if p and q have the same search language under RuleProof's semantics on
    surrogate-free strings (``domain`` None) or surrogate-free trimmed command lines
    (``"trimmed"``); (False, a word in the symmetric difference); or (None, reason)."""
    D = surrogate_free()
    if domain == "trimmed":
        from .universal import trimmed_commands
        D = sfa.intersect(D, trimmed_commands())
    elif domain is not None:
        raise ValueError(domain)
    a, b = sfa.intersect(_lang(p), D), sfa.intersect(_lang(q), D)
    for x, y in ((a, b), (b, a)):
        ok, w = sfa.included(x, y)
        if ok is not True:
            return ok, w
    return True, None


def translate_rule(doc: dict):
    """Translate every ``|re`` value of a Sigma rule document (a dict from YAML). Returns
    (translated document or None, per-regex outcomes, per-regex domain). The document is None
    unless every regex has a validated translation; regexes validated only on the trimmed
    domain (``\\Z`` written as ``$``) are reported as such and are exact only there."""
    outcomes = []
    det = doc.get("detection") or {}

    def tr(v):
        v = str(v)
        try:
            q = translate(v)
            ok, _ = validate(v, q)
            outcomes.append("validated_all_domain" if ok is True else f"invalid:{ok}")
            return q if ok is True else None, "all"
        except NotPortable:
            pass
        try:
            q = translate(v, dollar=True)
            ok, _ = validate(v, q, domain="trimmed")
            outcomes.append("validated_trimmed_domain" if ok is True else f"invalid_trimmed:{ok}")
            return q if ok is True else None, "trimmed"
        except NotPortable as e:
            outcomes.append("not_portable:" + str(e).split(" U+")[0][:40])
            return None, None

    new = {}
    good = True
    doms = []
    for name, sel in det.items():
        items = sel if isinstance(sel, list) else [sel]
        out_items = []
        for it in items:
            if not isinstance(it, dict):
                out_items.append(it)
                continue
            d = {}
            for k, v in it.items():
                if "|re" in k:
                    vs = v if isinstance(v, list) else [v]
                    tv = []
                    for x in vs:
                        q, dom = tr(x)
                        if q is None:
                            good = False
                        tv.append(q)
                        doms.append(dom)
                    d[k] = tv if isinstance(v, list) else tv[0]
                else:
                    d[k] = v
            out_items.append(d)
        new[name] = out_items if isinstance(sel, list) else out_items[0]
    if not good:
        return None, outcomes, doms
    nd = dict(doc)
    nd["detection"] = new
    return nd, outcomes, doms
