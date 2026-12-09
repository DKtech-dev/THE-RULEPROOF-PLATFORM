"""Certified obfuscation-hardening of Sigma rules (research extension).

Given a rule ``R`` and the ArgFuscator profiles of the tool it targets, synthesise a rule ``R'``
whose command-line atoms tolerate the generator's transformations, and establish *on the
emitted rule text* (compiled back by RuleProof):

P1  no detection is lost:      every event R matches, R' matches. Proved structurally -- every
                               widened atom occurs positively and its language includes the
                               original atom's (automata inclusion), and the condition is
                               monotone in positive atoms (formal/theories/Robust.v,
                               ``hardening_p1``) -- and re-checked by RuleProof's all-events
                               solver on ``R and not R'``.
P3  no evasion remains:        for every profile, every event R matches and every output x of
                               the generator on its command line, R' matches the event with x.
                               Reduced to one language inclusion per realised assignment of the
                               other atoms (``hardening_p3``), split into DNF terms, and decided
                               per literal (tau+(L(l)) <= L(l')) or, failing that, on the term's
                               joint image with exact confirmation of any counterexample.
P2  overshoot is measured:     a command R' accepts that is neither matched by R nor an output of
                               a matched command (a certified witness when one is found).

Synthesis is syntax-guided. Each command-line string atom that occurs *positively* (Sigma's
``contains``, ``startswith``, ``endswith``, exact, with wildcards, ``windash`` sets and
``cased``) becomes a regular-expression atom over the same parts in which every literal character
``c`` is replaced by the class of characters the generator can turn it into, and an *insertion
slot* -- any number of characters the generator can add -- follows every element:

    class(c)  = least set containing c (and the option characters any profile substitutes, if
                c is one), closed under Sigma's case folding, RandomCase's JavaScript flip and
                the one-character Sed replacements (homoglyphs)
    slot      = characters CharacterInsertion inserts and '"' (QuoteInsertion), widened to every
                character whose flip orbit avoids printable ASCII, closed like a class
    '"'       -> optional (QuoteInsertion's parity fix can delete an original '"')
    ' ' run   -> ' +' (the generator collapses separator runs)
    '\\', '/'  -> either slash, repeated, followed by any number of traversal segments
                (FilePathTransformer)
    literal runs -> alternatives for Sed statements with longer Find strings (option renamings
                such as ``encodedcommand`` -> ``ec``), also where the Find string overlaps the
                run and an adjacent ``*``
    leading / trailing whitespace of the atom may vanish at the ends of the command (trim)

Atoms under a negation (filters) are kept as they are: widening them would lose detections. An
obfuscation that makes a command *enter* a filter is reported as a ``filter-entry``
counterexample to P3 rather than hidden. The output is an ordinary Sigma rule: one named
selection per atom and a parenthesised condition.
"""
from __future__ import annotations

import ast
import time
from dataclasses import dataclass, field
from typing import Optional

import yaml

from . import logic, sfa, sigma
from . import argfuscator as af
from . import argfuscator_global as ag
from . import universal as uv
from .regex import Unsupported
from . import robustness as rb
from .charset import CharSet
from .solver import solve, Budget, SAT, UNSAT

TARGET = rb.DEFAULT_TARGET


@dataclass
class Adversary:
    """Character-level summary of a tool's profiles (union over its Windows profiles)."""
    inserted: CharSet
    quotes: bool
    option_chars: str
    random_case: bool
    sed: tuple = ()                     # Sed statements (any profile, any token type)
    paths: frozenset = frozenset()      # FilePathTransformer (and URL) slash rewrites
    windows: tuple = ()                 # further rewrite windows (find, replacements, ci):
                                        # Shorthands, ReorderArgs, Regex, UrlTransformer
    lower: bool = False                 # Shorthands lower-cases a rewritten token
    dup: CharSet = field(default_factory=CharSet)       # characters a Regex may double
    optional: CharSet = field(default_factory=CharSet)  # characters a Regex may delete

    @staticmethod
    def of(profiles):
        from . import argfuscator_mods as mods
        ins, q, opts, rc, sed, paths = CharSet(), False, set(), False, [], set()
        wins, lower, dup, optional = [], False, CharSet(), CharSet()

        def win(find, reps, ci, whole=False):
            st = Window(find, tuple(reps), ci, whole)
            if st not in wins:
                wins.append(st)
        for p in profiles:
            for name, params in p.ordered():
                if not p._uses(name, params):
                    continue
                if name == "Shorthands":
                    cs = af._flag(params.get("CaseSensitive"))
                    lower = lower or not cs
                    for key, options in mods.shorthand_table(p.args, cs).items():
                        win(key, options, not cs, whole=True)
                elif name == "ReorderArgs":
                    for al, alts in mods.swap_table(p.args).items():
                        win(al, alts, False, whole=True)
                elif name == "UrlTransformer":
                    for k in ("PathTraversal", "SubstituteSlashes"):
                        if af._flag(params.get(k)):
                            paths.add(k)
                    if af._flag(params.get("LeaveOutDoubleSlashes")):
                        win("://", [":/"], False)
                elif name == "Regex":
                    key = (params.get("RegexMatch"), params.get("RegexReplace"))
                    ci = not af._flag(params.get("CaseSensitive"))
                    if key == ("^(.)a$", "$1g"):
                        win("a", ["g"], ci)
                    elif key == ("^(.)c$", "$1command"):
                        win("c", ["command"], ci)
                    elif key == ('.msi(")?$', "$1"):
                        win(".msi", [""], ci)
                    elif key == ("/?/", "//"):
                        win("/", ["//"], False)
                    elif key == ("^([/-])([a-z]+)$", "$1r$2"):
                        win("/", ["/r"], False)
                        win("-", ["-r"], False)
                    elif key == ("^(\\w:)\\\\", "$1"):
                        win(":\\", [":"], False)
                    elif key == (":+$", " "):
                        win(":", [" "], False)
                        optional = sfa.cs_or(optional, CharSet.of(":"))
                    elif key == ("([a-zA-Z])$", "$1$1"):
                        dup = sfa.cs_or(dup, mods.LETTER)
                    elif key == ("(\\w)", "$1$1"):
                        dup = sfa.cs_or(dup, mods.WORD)
                    elif key == ("(\\w)\\w+", "$1"):
                        optional = sfa.cs_or(optional, mods.WORD)
                    elif key == ("^([0-9]+)$", "0$1"):
                        ins = sfa.cs_or(ins, CharSet.of("0"))
                    continue
                if name == "FilePathTransformer":
                    for k in ("PathTraversal", "SubstituteSlashes", "ExtraSlashes"):
                        if af._flag(params.get(k)):
                            paths.add(k)
                    if af._flag(params.get("PathTraversal")) and af._flag(params.get("ValidFilePaths")):
                        paths.add("ValidFilePaths")
                if name == "Sed":
                    sed += [st for st in af.sed_statements(params.get("SedStatements"))
                            if st not in sed]
                if name == "CharacterInsertion":
                    ins = sfa.cs_or(ins, CharSet.of("".join(params.get("Characters", []))))
                elif name == "QuoteInsertion":
                    q = True
                elif name == "OptionCharSubstitution":
                    opts |= set("".join(params.get("OutputOptionChars", [])))
                elif name == "RandomCase":
                    rc = True
        return Adversary(ins, q, "".join(sorted(opts)), rc, tuple(sed), frozenset(paths),
                         tuple(wins), lower, dup, optional)

    def slot(self, compact: bool = True) -> CharSet:
        """Characters the generator can insert, closed under RandomCase's flip (an inserted
        character can be flipped afterwards, and the hardened rule should be closed under the
        generator again: see ``verify``'s P4). ``compact`` adds every character whose flip
        orbit avoids printable ASCII, which keeps the emitted pattern short; completeness is
        unaffected, and the extra tolerance is measured as overshoot."""
        s = self.inserted
        if self.quotes:
            s = sfa.cs_or(s, CharSet.of('"'))
        if s.is_empty():
            return s
        if self.random_case:
            s = flip_closure(s)
        if compact:
            s = sfa.cs_or(s, _compact_extra())
        return self.close(s, slot=True)

    def close(self, cs: CharSet, slot: bool = False, cased: bool = True) -> CharSet:
        """Least superset of ``cs`` closed under RandomCase's flip (if enabled), Sigma's case
        folding (unless ``cased``) and the one-character Sed statements' replacements (in any
        order: a superset of the generator's order). In a ``slot`` the characters of every
        replacement are added, and window statements (longer Find strings) are applied when
        all their characters can be in the slot; outside a slot a replacement longer than one
        character is not representable and raises ValueError."""
        while True:
            nxt = cs
            if self.random_case:
                single, multi = sfa.flip_image(nxt)
                if multi and not slot:
                    raise ValueError("multi-character case flip not supported in a class")
                nxt = sfa.cs_or(nxt, single, *(CharSet.of(v) for _, v in multi))
            for st in self.sed:
                guards = [af.ci_class(ch) if st.ci else CharSet.of(ch) for ch in st.find]
                if len(guards) > 1 and not slot:
                    continue                    # windows: handled by tolerant_pattern
                if all(not sfa.cs_and(g, nxt).is_empty() for g in guards):
                    for r in st.replace:
                        if len(r) > 1 and not slot:
                            raise ValueError(f"multi-character Sed replacement {r!r} in a class")
                        if r:
                            nxt = sfa.cs_or(nxt, CharSet.of(r))
            if self.lower:                      # Shorthands writes the token lower-cased
                low = [js for js in (_js_lower_char(c) for c in _chars(nxt)) if len(js) == 1]
                if low:
                    nxt = sfa.cs_or(nxt, CharSet.of("".join(low)))
            if not cased:
                nxt = nxt.casefold_closure()
            if nxt == cs:
                return cs
            cs = nxt


def _chars(cs: CharSet, limit: int = 4096):
    """The characters of a set that a lower-casing can change (letters with a case mapping);
    sets are small around the literal characters this is used on."""
    from .sfa import js_tables
    low = js_tables()["lower"]
    for lo, hi in cs.iv:
        if hi - lo > limit:
            for cp in low:
                if lo <= cp <= hi:
                    yield chr(cp)
        else:
            for cp in range(lo, hi + 1):
                if cp in low:
                    yield chr(cp)


def _js_lower_char(c: str) -> str:
    from .sfa import js_tables
    return js_tables()["lower"].get(ord(c), c)


def flip_closure(cs: CharSet) -> CharSet:
    """Least superset of ``cs`` closed under the JavaScript case flip (every character of a
    multi-character flip included)."""
    while True:
        single, multi = sfa.flip_image(cs)
        add = sfa.cs_or(single, *(CharSet.of(v) for _, v in multi))
        nxt = sfa.cs_or(cs, add)
        if nxt == cs:
            return cs
        cs = nxt


_EXTRA = None


def _compact_extra() -> CharSet:
    """Characters outside printable ASCII from which no sequence of case flips reaches
    printable ASCII (so adding them to a slot keeps the slot flip-closed)."""
    global _EXTRA
    if _EXTRA is None:
        t = sfa.js_tables()["flip"]
        pre = {}
        for k, v in t.items():
            for ch in v:
                pre.setdefault(ord(ch), []).append(k)
        bad = set(range(0x20, 0x7F))
        todo = list(bad)
        while todo:
            b = todo.pop()
            for k in pre.get(b, []):
                if k not in bad:
                    bad.add(k)
                    todo.append(k)
        cs = sfa.cs_minus(CharSet.any(), CharSet([(0x20, 0x7E)]))
        for b in sorted(bad):
            if b > 0x7E or b < 0x20:
                cs = sfa.cs_minus(cs, CharSet([(b, b)]))
        _EXTRA = cs
    return _EXTRA


# ----------------------------------------------------------------------------- regex emission
def _esc_char(cp: int) -> str:
    c = chr(cp)
    if c.isascii() and (c.isalnum() or c in "_,;'<>=!@#%&`~:"):
        return c
    if cp == 0x20:
        return "\\x20"
    if cp <= 0xFFFF:
        return f"\\u{cp:04x}"
    return f"\\U{cp:08x}"


def _class(cs: CharSet) -> str:
    """A regex character class for ``cs``; negated when that is shorter (the insertion slots
    are 'everything but a few printable characters')."""
    comp = sfa.cs_minus(CharSet.any(), cs)
    if comp.is_empty():
        return r"[\s\S]"
    if len(comp.iv) < len(cs.iv) or any(hi > 0xFFFF for _, hi in cs.iv):
        return "[^" + "".join(_esc_char(lo) if lo == hi else _esc_char(lo) + "-" + _esc_char(hi)
                              for lo, hi in comp.iv) + "]"
    ivs = list(cs.iv)
    if len(ivs) == 1 and ivs[0][0] == ivs[0][1]:
        c = chr(ivs[0][0])
        return _esc_char(ivs[0][0]) if (c.isascii() and (c.isalnum() or c in " _,;'<>=!@#%&`~:")) \
            else "[" + _esc_char(ivs[0][0]) + "]"
    out = []
    for lo, hi in ivs:
        out.append(_esc_char(lo) if lo == hi else _esc_char(lo) + "-" + _esc_char(hi))
    return "[" + "".join(out) + "]"


def char_class(c: str, cased: bool, adv: Adversary) -> CharSet:
    """Characters the generator can turn ``c`` into (an over-approximation), closed so that the
    hardened rule is itself closed under the generator: option characters, the flip, folding
    (for case-insensitive atoms) and Sed replacements."""
    cs = CharSet.of(c)
    if c in adv.option_chars or (c in "-/" and adv.option_chars):
        cs = sfa.cs_or(cs, CharSet.of(adv.option_chars + "-/"))
    return adv.close(cs, cased=cased)


def path_slash(b: str, cased: bool, adv: Adversary, slot_re: str) -> str:
    """Tolerant regex for a path separator under FilePathTransformer: the slash (or the other
    one, SubstituteSlashes), repeated (ExtraSlashes), followed by any number of traversal
    segments ``kw b .. b`` / ``. b`` (PathTraversal), whose characters the later modifiers
    (quotes, case, Sed) may change like any other."""
    if "ValidFilePaths" in adv.paths:
        raise ValueError("FilePathTransformer with ValidFilePaths is not supported in hardening")
    cs = char_class(b, cased, adv)
    if "SubstituteSlashes" in adv.paths:
        cs = sfa.cs_or(cs, char_class("/" if b == "\\" else "\\", cased, adv))
    one = _class(cs) + slot_re
    run = "(?:" + one + ")+" if "ExtraSlashes" in adv.paths or "PathTraversal" in adv.paths else one
    if "PathTraversal" not in adv.paths:
        return run

    def lit(w):
        return "".join(_class(char_class(ch, cased, adv)) + slot_re for ch in w)
    kws = "|".join(lit(k) for k in af.PATH_KEYWORDS)
    return run + "(?:(?:" + kws + ")" + run + lit("..") + run + "|" + lit(".") + run + ")*"


MAX_VARIANTS = 32
P1_SOLVER_SECONDS = 10


@dataclass(frozen=True)
class Window:
    """A rewrite of a literal run: an occurrence of ``find`` (case-insensitively if ``ci``) may
    become any of ``replace``. A ``whole`` window rewrites a whole token (Shorthands,
    ReorderArgs): the occurrence must not continue a word inside the run, i.e. it is preceded
    by the run's start or an option character and followed by the run's end or a value
    character."""
    find: str
    replace: tuple
    ci: bool
    whole: bool = False


def window_variants(w: str, star_before: bool, star_after: bool, cased: bool, adv: Adversary):
    """Spellings of the literal run ``w`` after Sed statements with a Find string longer than
    one character (option renamings such as ``encodedcommand`` -> ``ec``), iterated: every
    occurrence of a Find string that overlaps the run -- reaching into an adjacent ``*`` when
    there is one -- may be replaced by one of its replacements. A character of the run is taken
    to match a Find character when the generator can turn it into one (its class meets the
    Find character's case class). None if the variants exceed MAX_VARIANTS."""
    wins = [Window(st.find, st.replace, st.ci) for st in adv.sed if len(st.find) > 1] + list(adv.windows)
    if not wins:
        return [w]
    out, todo = [w], [w]
    while todo:
        v = todo.pop()
        for st in wins:
            n = len(st.find)
            guards = [af.ci_class(ch) if st.ci else CharSet.of(ch) for ch in st.find]
            lo = -(n - 1) if star_before else 0
            hi = len(v) - 1 if star_after else len(v) - n
            for o in range(lo, hi + 1):
                if st.whole and ((o > 0 and v[o - 1] not in af.COMMON_OPTION_CHARS + adv.option_chars)
                                 or (o + n < len(v) and v[o + n] not in af.VALUE_CHARS)):
                    continue
                if all(not (0 <= o + j < len(v))
                       or not sfa.cs_and(char_class(v[o + j], cased, adv), guards[j]).is_empty()
                       for j in range(n)):
                    for r in st.replace:
                        u = v[:max(0, o)] + r + v[min(len(v), o + n):]
                        if u not in out:
                            if len(out) >= MAX_VARIANTS:
                                return None
                            out.append(u)
                            # a replacement containing its own Find string (Regex '/' -> '//')
                            # is applied once, as the generator does, not iterated
                            # (a whole-token rewrite, too: the generator applies it once)
                            if not st.whole and st.find.casefold() not in r.casefold():
                                todo.append(u)
    return out


def _with_windows(parts, cased: bool, adv: Adversary):
    """Replace each maximal run of literal characters (no separator or quote) by an ("alt",
    variants) part when Sed window statements can rewrite it."""
    if not adv.windows and not any(len(st.find) > 1 for st in adv.sed):
        return parts
    out, i = [], 0
    while i < len(parts):
        if parts[i][0] == "c" and parts[i][1] not in (af.SEPARATION_CHAR, '"'):
            j = i
            while j < len(parts) and parts[j][0] == "c" and parts[j][1] not in (af.SEPARATION_CHAR, '"'):
                j += 1
            w = "".join(p[1] for p in parts[i:j])
            vs = window_variants(w, i > 0 and parts[i - 1][0] == "*",
                                 j < len(parts) and parts[j][0] == "*", cased, adv)
            if vs is None:
                raise ValueError(f"too many Sed window variants of {w!r}")
            if len(vs) > 1:
                out.append(("alt", vs))
            else:
                out.extend(parts[i:j])
            i = j
        else:
            out.append(parts[i])
            i += 1
    return out


def regex_parts(pattern: str, ci: bool, dotall: bool):
    """The parts of a Sigma ``|re`` atom (a search) in the vocabulary of string atoms, for
    widening: single characters, classes and ``.*`` become ("c", ch), ("cls", cs) and ("*",);
    other nodes (alternation, repetition, groups) become ("rx", node), widened recursively.
    Anchors are allowed only at the ends. Raises ValueError or regex.Unsupported otherwise."""
    from .regex import parse_regex
    tree = parse_regex(pattern, ci, dotall)
    items = list(tree[1]) if tree[0] == "cat" else [tree]
    start = bool(items) and items[0][0] == "bol"
    if start:
        items = items[1:]
    end = None
    if items and items[-1][0] in ("eol", "soft_eol"):
        end = items[-1][0]
        items = items[:-1]
    parts = _rx_parts(items)
    if end == "soft_eol":                   # '$': the end, or before one final newline
        parts.append(("rx", ("rep", ("set", CharSet.of("\n")), 0, 1)))
    return ([] if start else [("*",)]) + parts + ([] if end else [("*",)])


def _rx_parts(items):
    out = []
    for n in items:
        if n[0] == "set":
            out.append(("c", chr(n[1].iv[0][0])) if len(n[1].iv) == 1 and n[1].iv[0][0] == n[1].iv[0][1]
                       else ("cls", n[1]))
        elif n[0] == "rep" and n[1][0] == "set" and n[1][1] == CharSet.any() and n[2] == 0 and n[3] is None:
            out.append(("*",))
        elif n[0] == "cat":
            out.extend(_rx_parts(n[1]))
        elif n[0] in ("alt", "rep"):
            out.append(("rx", n))
        else:
            raise ValueError(f"regex anchor inside the pattern ({n[0]})")
    return out


def tolerant_pattern(parts, cased: bool, adv: Adversary, compact: bool = True) -> str:
    """Regex (full match) for the tolerant image of a Sigma string atom's parts.

    Besides the per-character classes and insertion slots, two effects of the generator's
    re-spelling of a command are tolerated: a run of separators collapses to one, and
    whitespace that ends the matched text may coincide with the end of the command, which the
    generator trims (``String.prototype.trim``)."""
    slot = adv.slot(compact)
    s = slot_re = "(?:" + _class(slot) + ")*" if not slot.is_empty() else ""
    parts = _with_windows(list(parts), cased, adv)
    # A prefix (suffix) made only of '*' and whitespace literals can, when the whitespace
    # starts (ends) the command, be removed by the generator's trim: then the rest of the
    # pattern starts (ends) the command.
    def ws_or_star(p):
        return p[0] == "*" or (p[0] == "c" and p[1] in af.JS_TRIM) or \
            (p[0] == "cls" and not sfa.cs_and(p[1], CharSet.of(af.JS_TRIM)).is_empty())
    j = 0
    while j < len(parts) and ws_or_star(parts[j]):
        j += 1
    k = len(parts)
    while k > j and ws_or_star(parts[k - 1]):
        k -= 1
    lead = any(p[0] != "*" for p in parts[:j])
    trail = any(p[0] != "*" for p in parts[k:])

    def one(cs):                        # a class, doubled or deletable by a Regex statement
        r = _class(cs) + s
        if not sfa.cs_and(cs, adv.optional).is_empty():
            return "(?:" + r + "){0,2}" if not sfa.cs_and(cs, adv.dup).is_empty() else "(?:" + r + ")?"
        if not sfa.cs_and(cs, adv.dup).is_empty():
            return "(?:" + r + "){1,2}"
        return r

    def char(ch):
        if ch in "\\/" and adv.paths:
            return path_slash(ch, cased, adv, s)
        if ch == '"' and adv.quotes:
            return '"?' + s
        if ch == af.SEPARATION_CHAR:
            return " +" + s
        return one(char_class(ch, cased, adv))

    def render(ps):
        out = []
        i = 0
        while i < len(ps):
            p = ps[i]
            if p[0] == "*":
                out.append(r"[\s\S]*")
            elif p[0] == "?":
                out.append(r"[\s\S]" + s)
            elif p[0] == "c" and p[1] == af.SEPARATION_CHAR:
                j = i
                while j < len(ps) and ps[j][0] == "c" and ps[j][1] == af.SEPARATION_CHAR:
                    j += 1
                out.append(" +" + s)               # a run of separators collapses to one
                i = j
                continue
            elif p[0] == "c":
                # a path separator under FilePathTransformer; an original quote the parity
                # fix may delete; otherwise the character's class
                out.append(char(p[1]))
            elif p[0] == "alt":                 # window variants of a literal run
                out.append("(?:" + "|".join("".join(char(ch) for ch in v) for v in p[1]) + ")")
            elif p[0] == "rx":                  # a regex node: widened recursively
                n = p[1]
                if n[0] == "alt":
                    out.append("(?:" + "|".join(render(_with_windows(_rx_parts([c]), cased, adv))
                                                for c in n[1]) + ")")
                else:
                    lo, hi = n[2], n[3]
                    q = "{%d,%s}" % (lo, "" if hi is None else hi)
                    out.append("(?:" + render(_with_windows(_rx_parts([n[1]]), cased, adv)) + ")" + q)
            elif p[0] in ("set", "cls"):
                cs = p[1] if cased else p[1].casefold_closure()
                if any(ch in p[1] for ch in "-/"):
                    cs = sfa.cs_or(cs, CharSet.of(adv.option_chars + "-/"))
                try:
                    cs = adv.close(cs, cased=cased)
                except ValueError:
                    pass                        # verification decides what is left out
                slashes = [b for b in "/\\" if b in cs] if adv.paths else []
                # a one-character window (Regex '-' -> '-r') on a member of the set
                reps = [r for st in adv.windows if len(st.find) == 1
                        and not sfa.cs_and(cs, af.ci_class(st.find) if st.ci else CharSet.of(st.find)).is_empty()
                        for r in st.replace]
                if slashes or reps:             # FilePathTransformer may rewrite a slash member
                    rest = sfa.cs_minus(cs, CharSet.of("/\\")) if slashes else cs
                    alts = ([one(rest)] if not rest.is_empty() else []) + \
                           [path_slash(b, cased, adv, s) for b in slashes] + \
                           ["".join(char(ch) for ch in r) if r else "" for r in dict.fromkeys(reps)]
                    out.append("(?:" + "|".join(alts) + ")")
                else:
                    out.append(one(cs))
            else:
                raise ValueError(f"unsupported part {p!r}")
            i += 1
        return "".join(out)
    pre, mid, post = render(parts[:j]), render(parts[j:k]), render(parts[k:])
    if lead and slot_re and pre.endswith(slot_re):
        # (pre)? slot mid: the whitespace (and what precedes it) may be gone, the slot stays
        head = "(?:" + pre[:-len(slot_re)] + ")?" + slot_re
    elif lead:
        head = "(?:" + pre + "|" + slot_re + ")"
    else:
        head = pre
    tail = "(?:" + post + ")?" if trail else post
    return r"\A" + head + mid + tail + r"\Z"


# ----------------------------------------------------------------------------- rule emission
def _key_value(atom):
    key, _, val = atom.text.partition(": ")
    return key, ast.literal_eval(val)


@dataclass
class Repair:
    rule: str
    tool: str
    doc: Optional[dict] = None
    yaml_text: Optional[str] = None
    p1: Optional[bool] = None               # no detection lost
    p3: Optional[bool] = None               # complete under every profile
    p2_tight: Optional[bool] = None         # False: a certified overshoot witness exists
    overshoot_example: Optional[str] = None
    counterexample: Optional[str] = None    # P3 failure
    cex_kind: Optional[str] = None          # "filter-entry" or "residual"
    counterexample_original: Optional[str] = None   # matched command it is generated from
    overshoot: dict = field(default_factory=dict)   # widened atom -> overshoot witness or None
    closed_terms: int = 0                   # DNF terms proved compositionally (per literal)
    literal_checks: list = field(default_factory=list)  # (profile, atom, polarity, closed?)
    imaged_terms: int = 0                   # DNF terms decided by their joint image
    rewritten_atoms: int = 0
    reason: Optional[str] = None
    seconds: float = 0.0
    details: list = field(default_factory=list)
    widened: list = field(default_factory=list)
    p1_solver: Optional[bool] = None        # P1 re-checked by the all-events solver


def harden(rule, profiles, tool, *, check=True, max_states=400_000) -> Repair:
    t0 = time.time()
    rep = Repair(rule.title or "", tool)
    adv = Adversary.of(profiles)
    names = {}
    sels = {}
    rewritten = 0

    def sel_for(atom_doc):
        key = repr(atom_doc)
        if key not in names:
            names[key] = f"s{len(names) + 1}"
            sels[names[key]] = atom_doc
        return names[key]

    widened = []                             # (original atom, emitted regex) pairs

    def emit(f, pos=True):
        nonlocal rewritten
        k = f[0]
        if k == "true":
            raise ValueError("constant true in condition")
        if k == "false":
            raise ValueError("constant false in condition")
        if k == "atom":
            a = f[1]
            if a.kind == "unsup":
                raise ValueError(f"unsupported atom: {a.text}")
            parts = None
            if pos and a.field == TARGET and a.kind == "str":
                parts, cased = a.payload
            elif pos and a.field == TARGET and a.kind == "regex":
                try:
                    parts, cased = regex_parts(*a.payload), not a.payload[1]
                except (ValueError, Unsupported, RecursionError):
                    parts = None                # kept as written (verification reports a gap)
            if parts is not None:
                # only positive occurrences are widened: widening an atom under a negation
                # (a filter) would lose detections
                pat = tolerant_pattern(parts, cased, adv)
                rewritten += 1
                widened.append((a, pat))
                return sel_for({f"{TARGET}|re": pat})
            key, val = _key_value(a)
            if a.field is None or key.startswith("keywords"):
                raise ValueError("keyword atoms are not re-emitted")
            # one value of a '|all' list: the conjunction is already in the formula, and a
            # single value under '|all' does not compile
            key = "|".join(m for m in key.split("|") if m != "all")
            return sel_for({key: val})
        if k == "not":
            return f"not {emit(f[1], not pos)}"
        if k in ("and", "or"):
            return "(" + f" {k} ".join(emit(x, pos) for x in f[1]) + ")"
        raise ValueError(k)
    try:
        cond = emit(rule.formula)
    except (ValueError, SyntaxError) as e:
        rep.reason = str(e)
        return _fin(rep, t0)
    rep.widened = widened
    doc = {
        "title": (rule.title or "") + " (obfuscation-hardened)",
        "status": "experimental",
        "description": f"Hardened by RuleProof against the ArgFuscator profiles of {tool}.",
        "logsource": rule.doc.get("logsource", {}),
        "detection": dict(sels, condition=cond),
        "level": rule.doc.get("level", "medium"),
    }
    rep.doc = doc
    rep.yaml_text = yaml.safe_dump(doc, sort_keys=False, allow_unicode=False, width=10_000)
    rep.rewritten_atoms = rewritten
    if check:
        verify(rule, rep, profiles, tool, max_states=max_states)
    return _fin(rep, t0)


def _drop_negated_target(f, pos=True):
    """f with every command-line atom under a negation replaced by false (filters dropped)."""
    k = f[0]
    if k == "atom":
        return f if (pos or f[1].field != TARGET) else (logic.FALSE if not pos else f)
    if k == "not":
        return logic.Not(_drop_negated_target(f[1], not pos))
    if k == "and":
        return logic.And(*[_drop_negated_target(x, pos) for x in f[1]])
    if k == "or":
        return logic.Or(*[_drop_negated_target(x, pos) for x in f[1]])
    return f


def _regex_language(pat):
    doc = {"title": "a", "logsource": {"product": "windows"},
           "detection": {"s": {f"{TARGET}|re": pat}, "condition": "s"}}
    r = compile_doc(doc)
    if r.error:
        raise ValueError(r.error)
    return uv.language(r.formula)


def compile_doc(doc):
    return sigma.compile_rule(yaml.safe_load(yaml.safe_dump(doc)))


def verify(rule, rep: Repair, profiles, tool, *, max_states=400_000):
    """Re-compile the emitted rule and establish P1, P3 and the P2 measure."""
    R2 = compile_doc(rep.doc)
    if R2.error:
        rep.reason = f"emitted rule does not compile: {R2.error}"
        return
    # P1, structurally: the emitted condition has the original's shape, every widened atom
    # occurs positively, and each widened atom includes the original atom's language; the
    # condition is monotone in its positive atoms, so R <= R'.
    p1 = True
    for a, pat in rep.widened:
        la = uv.language(("atom", a))
        lb = _regex_language(pat)
        ok, w = sfa.included(la, lb)
        if ok is not True:
            p1 = ok if ok is None else False
            rep.reason = rep.reason or f"P1: widened atom misses {w!r}"
    rep.p1 = p1
    # ... and re-checked by RuleProof's all-events solver on the compiled rule text
    # (a second opinion: P1 is proved above; on large widened patterns the solver often runs out
    # of budget, which is recorded as inconclusive)
    res = solve(logic.And(rule.formula, logic.Not(R2.formula)), Budget(deadline=time.monotonic() + P1_SOLVER_SECONDS))
    rep.p1_solver = {UNSAT: True, SAT: False}.get(res.status)
    if rep.p1_solver is False:
        rep.p1 = False
    try:
        groups = uv.phi_groups(rule, TARGET, extra=(R2.formula,))
    except rb._Abstain as e:
        rep.reason = e.reason
        return
    p3, tight = True, True
    wide = {uv._ident(a): _regex_language(pat) for a, pat in rep.widened}
    for p in profiles:
        G = ag.GlobalModel.of(p, tool)
        lit_ok = {}

        def literal_ok(lit):
            """tau+(L(lit)) <= L(lit'), lit' the emitted literal (widened if positive)."""
            key = (uv._ident(lit[0]), lit[1])
            if key not in lit_ok:
                L = uv.language(uv.literal_formula(lit))
                out = wide.get(key[0]) if lit[1] else None
                if out is None:
                    out = L
                # The local over-approximation only (bounded): when it fails, the terms that
                # contain the literal are decided by p3_term on their joint image (a smaller
                # language than the literal's). The local image contains tau+(L), so a word
                # outside it is a certified overshoot witness.
                try:
                    img = ag.LocalModel.of(p).image(L, max_states=uv.LOCAL_MAX_STATES)
                    ok, _ = sfa.included(img, out, max_pairs=uv.LOCAL_MAX_PAIRS)
                except MemoryError:
                    img, ok = None, "local check over budget"
                lit_ok[key] = ok is True
                rep.literal_checks.append((p.index, lit[0].text, lit[1], ok))
                if img is not None and lit[1] and key[0] in wide and rep.overshoot.get(key[0]) is None:
                    try:
                        rep.overshoot[key[0]] = overshoot_witness(L, out, [img])
                    except MemoryError:
                        rep.overshoot.setdefault(key[0], None)
            return lit_ok[key]

        for g in groups:
            phi, phi2 = g.phi, g.others[0]
            Lv2 = None                          # built only if some term needs it
            terms = uv.term_literals(phi)
            if terms is None:
                terms = [None]
            for term in terms:
                if term is not None and all(literal_ok(l) for l in term):
                    rep.closed_terms += 1
                    continue
                Lt = uv.language(uv.term_formula(term)) if term is not None else uv.language(phi)
                if not Lt.final:
                    continue
                if Lv2 is None:
                    Lv2 = uv.language(phi2)
                try:
                    ok, w, c = p3_term(G, p, Lt, Lv2)
                except MemoryError:
                    ok, w, c = None, "state explosion in the whole-language image", None
                rep.imaged_terms += 1
                if ok is False and g.event(rule) is None:
                    break                       # no event realises this group: vacuous
                if ok is False:
                    p3 = False
                    if rep.counterexample is None:
                        rep.counterexample, rep.counterexample_original = w, c
                        # filter entry: the output escapes only through an exclusion (a
                        # command-line atom under a negation) that the obfuscation made it match
                        unfiltered = uv.language(_drop_negated_target(phi2))
                        rep.cex_kind = "filter-entry" if unfiltered.accepts(w) else "residual"
                    break
                if ok is None:
                    if p3 is True:
                        p3 = None
                    rep.reason = rep.reason or f"P3 inconclusive: {w}"
    ws = [w for w in rep.overshoot.values() if w is not None]
    tight = False if ws else None
    rep.overshoot_example = ws[0] if ws else None
    rep.p3, rep.p2_tight = p3, tight


MAX_P3_REFINEMENTS = 4


def p3_term(G, profile, Lt, Lv2, langs=None):
    """Decide tau(Lt) <= Lv2 for the exact generator: (True, None, None), or (False, x, c)
    with x an exact generator output of the original c in Lt that Lv2 rejects, or
    (None, reason, None). tau+ counterexamples that are spurious for the exact generator are
    excluded (their original removed from Lt) and the check repeated."""
    L = Lt
    if langs is None and uv.local_included(profile, L, Lv2):
        return True, None, None
    mf = "over"
    for _ in range(MAX_P3_REFINEMENTS + 2):
        if langs is None:
            langs = G.chain(L, multi_flip=mf)
        ok, x = sfa.included(langs[-1], Lv2)
        if ok is not False:
            return ok, x, None
        c = G.preimage(L, langs, x)
        langs = None
        if c is None:
            if mf == "over":
                mf = "exact"
                continue
            return None, f"no original for {x!r}", None
        try:
            ok2, x2 = profile.escapes(c, Lv2)
        except af.OutOfDomain:
            ok2, x2 = True, None        # outside the exact domain: not a generator input
        if ok2 is False:
            return False, x2, c
        if ok2 is None:
            return None, x2, None
        L = sfa.compact(sfa.difference(L, sfa.literal(c)))
    return None, "refinement bound reached (typing over-approximation)", None


def overshoot_witness(Lv, Lv2, imgs, samples=12):
    """A command the hardened language accepts that is neither in Lv nor a generator output
    of a command in Lv (exact NFA membership in the images), or None if none is found among
    ``samples`` short words of Lv2 minus Lv."""
    base = sfa.intersect(Lv2, sfa.complement(Lv))
    for prefer in ("xaZ09_-. ", " a-", "\u00ad\""):
        extra = base
        for _ in range(samples // 3):
            w = sfa.shortest_word(extra, prefer)
            if w is None:
                break
            if not any(img.accepts(w) for img in imgs):
                return w
            # exclude w: a product with the complement of one word (small, no determinisation
            # of the large language)
            extra = sfa.intersect(extra, sfa.complement(sfa.literal(w)))
    return None


def _fin(rep, t0):
    rep.seconds = round(time.time() - t0, 2)
    return rep
