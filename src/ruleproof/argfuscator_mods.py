"""Exact transducers for ArgFuscator's Regex, ReorderArgs, Shorthands and UrlTransformer modifiers.

Research extension (obfuscation-robustness); not part of the submitted system.

Each builder transliterates one ``GenerateOutput`` of ArgFuscator (``src/Modifiers/*.ts``, commit
``aeca415``) into a symbolic finite transducer on one token's content, in the conventions of
:mod:`ruleproof.argfuscator`: the token content at the point the modifier runs is a string of
code points; a coin flip that fails leaves the token unchanged, and a probability of 1 forces the
rewrite wherever it applies.

* **Regex** (``content.replace(new RegExp(match, ci ? "i" : ""), replace)`` -- the first match
  only). JavaScript's leftmost, priority-ordered (greedy) matching is not reproduced by a general
  compiler: each statement that occurs in the Windows models is characterised by hand
  (:data:`REGEX_STATEMENTS`) and checked against V8's ``RegExp`` (tests/test_argfuscator_mods.py).
  A statement outside the table makes the profile skip the modifier, as before.
* **ReorderArgs** with only ``SwapLongShortForm`` (the one Windows profile that uses it): a token
  equal to an alias is replaced by another alias of the first argument group listing it. The
  loop does not test the token type, so it applies to every token.
* **Shorthands**: the substitution table is computed by transliterating the constructor; a token
  whose normalised form is a key is lower-cased and its key replaced by one of the shortenings.
* **UrlTransformer**: PathTraversal, LeaveOutDoubleSlashes and SubstituteSlashes are exact
  transducers. IpToHex maps a dotted quad to an integer in decimal or hexadecimal, an arithmetic
  function no small transducer computes: :class:`IpToHexSFT` is a transducer for a *superset*
  (the quad replaced by any number) together with the exact inverse image of a word, so that
  closures built with it are supersets (``exact`` False) and every counterexample is confirmed by
  exact membership (:func:`ruleproof.sfa.word_chain`).

Contents at the Regex and ReorderArgs stages are in the Basic Multilingual Plane (the command is,
and the modifiers that run before them write BMP characters only); UrlTransformer and Shorthands
run after Sed, which may write astral characters, and handle them with JavaScript's UTF-16
semantics where it matters (a regular-expression ``.`` or ``[^/]`` reads one code unit).
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Optional

from .charset import CharSet
from . import sfa
from .sfa import SFT, SNFA, ANY, cs_and, cs_minus, cs_or

BMP = CharSet([(0, 0xD7FF), (0xE000, 0xFFFF)])
ASTRAL = CharSet([(0x10000, 0x10FFFF)])
DIGIT = CharSet([(ord("0"), ord("9"))])
LOWER = CharSet([(ord("a"), ord("z"))])
UPPER = CharSet([(ord("A"), ord("Z"))])
LETTER = cs_or(LOWER, UPPER)
WORD = cs_or(LETTER, DIGIT, CharSet.of("_"))          # \w without the u flag, with or without i
HEXDIGIT = cs_or(DIGIT, CharSet([(ord("a"), ord("f"))]))


def _af():
    from . import argfuscator as af
    return af


def _lt() -> CharSet:
    return CharSet.of(_af().LINE_TERMINATORS)


def _dot() -> CharSet:
    """A regular-expression ``.`` on BMP content: any code unit but a line terminator."""
    return cs_minus(BMP, _lt())


# ------------------------------------------------------------------------- SFT combinators
def identity_on(m: SNFA) -> SFT:
    """The identity relation restricted to the language of ``m``."""
    T = SFT()
    for _ in range(len(m.trans)):
        T.new()
    for s, row in enumerate(m.trans):
        for cs, t in row:
            if cs is None:
                T.add(s, None, ("str", ""), t)
            else:
                T.add(s, cs, ("copy",), t)
    T.start, T.final = set(m.start), set(m.final)
    return T


def union(*Ts: SFT) -> SFT:
    U = SFT()
    for T in Ts:
        base = len(U)
        for _ in range(len(T)):
            U.new()
        for s, row in enumerate(T.trans):
            for g, o, t in row:
                U.add(base + s, g, o, base + t)
        U.start |= {base + s for s in T.start}
        U.final |= {base + s for s in T.final}
    return U


def _with_coin(rewrite: SFT, match: SNFA, forced: bool) -> SFT:
    """``CoinFlip(p) && matches ? rewrite : unchanged``."""
    if not forced:
        return union(rewrite, SFT.identity())
    return union(rewrite, identity_on(sfa.complement(match)))


def _lang(*parts) -> SNFA:
    """Concatenation of CharSets (one character), strings (literal) and SNFAs."""
    ms = []
    for p in parts:
        if isinstance(p, CharSet):
            ms.append(sfa.charset_lang(p))
        elif isinstance(p, str):
            ms.append(sfa.literal(p))
        else:
            ms.append(p)
    return sfa.concat(*ms)


def _star(cs: CharSet) -> SNFA:
    return sfa.any_string(cs)


def _per_char(T, s, guard, t, fmt):
    """Transitions s -> t reading one character c of ``guard`` and writing fmt(c) (a string).
    Used where the output repeats the input character (``$1$1``)."""
    for lo, hi in guard.iv:
        for cp in range(lo, hi + 1):
            c = chr(cp)
            T.add(s, CharSet.of(c), ("str", fmt(c)), t)


def _ci(ch: str, ci: bool) -> CharSet:
    """A pattern character under JavaScript's non-unicode /i Canonicalize: an ASCII letter matches
    its two cases only (a non-ASCII character never canonicalises to an ASCII one)."""
    if ci and ch.isascii() and ch.isalpha():
        return CharSet.of(ch.lower() + ch.upper())
    return CharSet.of(ch)


# ===================================================================================== Regex
def _rx_two_char(second: str, out_suffix: str, ci: bool):
    """``^(.)X$`` -> ``$1`` + out_suffix: a two-character token ending in X."""
    T = SFT()
    s0, s1, f = T.new(), T.new(), T.new()
    T.start, T.final = {s0}, {f}
    T.add(s0, _dot(), ("copy",), s1)
    T.add(s1, _ci(second, ci), ("str", out_suffix), f)
    return T, _lang(_dot(), _ci(second, ci))


def _rx_word_run(ci: bool):
    """``(\\w)\\w+`` -> ``$1``: the first run of two or more word characters becomes its first
    character (the leftmost match starts where the first ``\\w\\w`` occurs, which is the start of
    a run; the greedy ``\\w+`` takes the rest of that run)."""
    T = SFT()
    a, b, e, c = T.new(), T.new(), T.new(), T.new()
    T.start, T.final = {a}, {e, c}
    nonw = cs_minus(ANY, WORD)
    T.add(a, nonw, ("copy",), a)
    T.add(a, WORD, ("copy",), b)              # a word character after a non-word one (or first)
    T.add(b, nonw, ("copy",), a)
    T.add(b, WORD, ("str", ""), e)            # the second character of the first \w\w: erased
    T.add(e, WORD, ("str", ""), e)
    T.add(e, nonw, ("copy",), c)
    T.copy_loop(c)
    return T, _lang(_star(ANY), WORD, WORD, _star(ANY))


def _rx_slash(ci: bool):
    """``/?/`` -> ``//``: at the first '/', the match is '//' (unchanged) if a second '/'
    follows, else '/' (doubled)."""
    T = SFT()
    a, d, s2, c = T.new(), T.new(), T.new(), T.new()
    T.start, T.final = {a}, {d, c}
    sl, nsl = CharSet.of("/"), cs_minus(ANY, CharSet.of("/"))
    T.add(a, nsl, ("copy",), a)
    T.add(a, sl, ("str", "//"), d)
    T.add(d, nsl, ("copy",), c)
    T.add(a, sl, ("copy",), s2)
    T.add(s2, sl, ("copy",), c)
    T.copy_loop(c)
    return T, _lang(_star(ANY), "/", _star(ANY))


def _rx_msi(ci: bool):
    """``.msi(")?$`` -> ``$1``: a token ending in ``Xmsi`` or ``Xmsi"`` loses ``Xmsi`` (the
    group is undefined, i.e. empty, without the quote). Only one start position can match."""
    T = SFT()
    p, x, m, s, i, f, q = (T.new() for _ in range(7))
    T.start, T.final = {p}, {f}
    T.copy_loop(p)
    T.add(p, _dot(), ("str", ""), m)
    T.add(m, _ci("m", ci), ("str", ""), s)
    T.add(s, _ci("s", ci), ("str", ""), i)
    T.add(i, _ci("i", ci), ("str", ""), q)
    T.add(q, None, ("str", ""), f)
    T.add(q, CharSet.of('"'), ("copy",), f)
    tail = sfa.opt(sfa.literal('"'))
    return T, _lang(_star(ANY), _dot(), _ci("m", ci), _ci("s", ci), _ci("i", ci), tail)


def _rx_option_letters(ci: bool):
    """``^([/-])([a-z]+)$`` -> ``$1r$2``."""
    letters = LETTER if ci else LOWER
    T = SFT()
    s0, s1, f = T.new(), T.new(), T.new()
    T.start, T.final = {s0}, {f}
    for o in "/-":
        T.add(s0, CharSet.of(o), ("str", o + "r"), s1)
    T.add(s1, letters, ("copy",), f)
    T.add(f, letters, ("copy",), f)
    return T, _lang(CharSet.of("/-"), sfa.plus(sfa.charset_lang(letters)))


def _rx_last_letter(ci: bool):
    """``([a-zA-Z])$`` -> ``$1$1``: a final ASCII letter is doubled."""
    T = SFT()
    p, f = T.new(), T.new()
    T.start, T.final = {p}, {f}
    T.copy_loop(p)
    _per_char(T, p, LETTER, f, lambda c: c + c)
    return T, _lang(_star(ANY), LETTER)


def _rx_first_word(ci: bool):
    """``(\\w)`` -> ``$1$1``: the first word character is doubled."""
    T = SFT()
    p, c = T.new(), T.new()
    T.start, T.final = {p}, {c}
    T.add(p, cs_minus(ANY, WORD), ("copy",), p)
    _per_char(T, p, WORD, c, lambda ch: ch + ch)
    T.copy_loop(c)
    return T, _lang(_star(ANY), WORD, _star(ANY))


def _rx_digits(ci: bool):
    """``^([0-9]+)$`` -> ``0$1``."""
    T = SFT()
    a, b, g = T.new(), T.new(), T.new()
    T.start, T.final = {a}, {g}
    T.add(a, None, ("str", "0"), b)
    T.add(b, DIGIT, ("copy",), g)
    T.add(g, DIGIT, ("copy",), g)
    return T, sfa.plus(sfa.charset_lang(DIGIT))


def _rx_drive_backslash(ci: bool):
    """``^(\\w:)\\\\`` -> ``$1``: ``X:\\`` at the start loses the backslash."""
    T = SFT()
    s0, s1, s2, c = T.new(), T.new(), T.new(), T.new()
    T.start, T.final = {s0}, {c}
    T.add(s0, WORD, ("copy",), s1)
    T.add(s1, CharSet.of(":"), ("copy",), s2)
    T.add(s2, CharSet.of("\\"), ("str", ""), c)
    T.copy_loop(c)
    return T, _lang(WORD, ":", "\\", _star(ANY))


def _rx_trailing_colons(ci: bool):
    """``:+$`` -> ``' '``: the maximal trailing run of colons becomes one space (the leftmost
    match starts at the beginning of that run)."""
    T = SFT()
    a, ac, r, f = T.new(), T.new(), T.new(), T.new()
    T.start, T.final = {a}, {f}
    col, ncol = CharSet.of(":"), cs_minus(ANY, CharSet.of(":"))
    T.add(a, ncol, ("copy",), a)
    T.add(a, col, ("copy",), ac)               # a colon run that is not trailing
    T.add(ac, col, ("copy",), ac)
    T.add(ac, ncol, ("copy",), a)
    T.add(a, col, ("str", ""), r)              # the trailing run
    T.add(r, col, ("str", ""), r)
    T.add(r, None, ("str", " "), f)
    return T, _lang(_star(ANY), ":")


# (RegexMatch, RegexReplace) -> builder(ci). Every entry is checked against V8, for both values
# of CaseSensitive, in tests/test_argfuscator_mods.py.
REGEX_STATEMENTS = {
    ("^(.)a$", "$1g"): lambda ci: _rx_two_char("a", "g", ci),
    ("(\\w)\\w+", "$1"): _rx_word_run,
    ("/?/", "//"): _rx_slash,
    ('.msi(")?$', "$1"): _rx_msi,
    ("^([/-])([a-z]+)$", "$1r$2"): _rx_option_letters,
    ("([a-zA-Z])$", "$1$1"): _rx_last_letter,
    ("(\\w)", "$1$1"): _rx_first_word,
    ("^(.)c$", "$1command"): lambda ci: _rx_two_char("c", "command", ci),
    ("^([0-9]+)$", "0$1"): _rx_digits,
    ("^(\\w:)\\\\", "$1"): _rx_drive_backslash,
    (":+$", " "): _rx_trailing_colons,
}


def regex_supported(params) -> bool:
    return (params.get("RegexMatch"), params.get("RegexReplace")) in REGEX_STATEMENTS


def sft_regex(params, forced: bool) -> SFT:
    key = (params.get("RegexMatch"), params.get("RegexReplace"))
    ci = not _af()._flag(params.get("CaseSensitive"))
    rewrite, match = REGEX_STATEMENTS[key](ci)
    return _with_coin(rewrite, match, forced)


# =============================================================================== ReorderArgs
def reorder_supported(params) -> bool:
    flag = _af()._flag
    return (flag(params.get("SwapLongShortForm")) and not flag(params.get("CombineShortForm"))
            and not flag(params.get("RandomiseOrder"))
            and not flag(params.get("InsertRedundantShortforms")))


def swap_table(args) -> dict:
    """{token content: [replacement aliases]}: ``FoundArguments[0]``, the first group listing the
    content, without the content itself."""
    out = {}
    for a in args:
        for al in a.aliases:
            if al in out:
                continue
            first = next(g for g in args if al in g.aliases)
            alts = [z for z in first.aliases if z != al]
            if alts:
                out[al] = alts
    return out


def sft_swap_long_short(args, forced: bool) -> SFT:
    table = swap_table(args)
    R = SFT()
    s0, f = R.new(), R.new()
    R.start, R.final = {s0}, {f}
    for al, alts in table.items():
        prev = s0
        for ch in al:
            nxt = R.new()
            R.add(prev, CharSet.of(ch), ("str", ""), nxt)
            prev = nxt
        for z in dict.fromkeys(alts):
            R.add(prev, None, ("str", z), f)
    match = sfa.union(*[sfa.literal(a) for a in table]) if table else sfa.empty_lang()
    return _with_coin(R, match, forced)


# ================================================================================ Shorthands
def js_lower(s: str) -> str:
    low = sfa.js_tables()["lower"]
    return "".join(low.get(ord(c), c) for c in s)


def shorthand_norm(s: str, case_sensitive: bool, strip_option_char: bool = True) -> str:
    """``Shorthands.NormaliseArgument``."""
    af = _af()
    r = s
    if strip_option_char and any(s.startswith(x) for x in af.COMMON_OPTION_CHARS):
        r = s[1:]
    if not case_sensitive:
        r = js_lower(r)
    if r and r[-1] in af.VALUE_CHARS:
        r = r[:-1]
    return r


def shorthand_table(args, case_sensitive: bool) -> dict:
    """The constructor's ``Substitutions`` map (insertion order and overwriting as in a Map)."""
    af = _af()
    flat = [al for a in args for al in a.aliases]
    for al in flat:
        if any(ord(c) > 0xFFFF for c in al):
            raise af.OutOfDomain("Shorthands: an argument outside the BMP")
    commands = list(dict.fromkeys(shorthand_norm(x, case_sensitive) for x in flat))
    subs = {}
    for command in commands:
        suffix = command[-1] if command and command[-1] in af.VALUE_CHARS else ""
        if len(command) <= 1:
            continue
        others = [c for c in commands if c != command]
        for i in range(1, len(command)):
            short = command[:i]
            if all(o[:i] != short for o in others):
                options = [command[:i + j] + suffix for j in range(len(command) - i)]
                subs[command] = options
                for o in options:
                    subs[o] = options
                break
    return subs


def js_replace_first(s: str, pattern: str, replacement: str) -> str:
    """``s.replace(pattern, replacement)`` for a string pattern (GetSubstitution: $$, $&, $`, $')."""
    i = s.find(pattern)
    if i < 0:
        return s
    out, k = [], 0
    while k < len(replacement):
        ch = replacement[k]
        nxt = replacement[k + 1] if k + 1 < len(replacement) else ""
        if ch == "$" and nxt in "$&`'":
            out.append({"$": "$", "&": pattern, "`": s[:i], "'": s[i + len(pattern):]}[nxt])
            k += 2
        else:
            out.append(ch)
            k += 1
    return s[:i] + "".join(out) + s[i + len(pattern):]


def shorthand_outputs(content: str, subs: dict, case_sensitive: bool) -> list:
    """The contents ``GenerateOutput`` can write for a token when its coin flip succeeds."""
    af = _af()
    token = shorthand_norm(content, case_sensitive)
    if token not in subs:
        return [content]
    tok = content
    suffix = tok[-1] if tok and tok[-1] in af.VALUE_CHARS else ""
    if suffix:
        tok = tok[:-1]
    original = shorthand_norm(tok, case_sensitive, False)
    return list(dict.fromkeys(js_replace_first(original, token, o + suffix) for o in subs[token]))


@lru_cache(maxsize=None)
def _lower_preimage(ch: str) -> CharSet:
    """Characters whose JavaScript lower case is exactly ``ch``."""
    low = sfa.js_tables()["lower"]
    cps = [k for k, v in low.items() if v == ch]
    if js_lower(ch) == ch:
        cps.append(ord(ch))
    return CharSet.of("".join(chr(c) for c in cps))


def sft_shorthands(args, params, forced: bool) -> SFT:
    """Identity, or (coin) the rewrite of a token whose normalised form is a key. The output
    depends only on the option character, the key and the value-character suffix, so it is
    computed by the transliteration (:func:`shorthand_outputs`) on a representative content.

    The keys are read through a trie, one per leading option character (or none): the guards of
    distinct key characters are disjoint (exact characters, or the disjoint preimages of the
    JavaScript lower-casing), so the reader is deterministic and its image of a language stays
    small even for tables with hundreds of keys."""
    af = _af()
    cs = af._flag(params.get("CaseSensitive"))
    subs = shorthand_table(args, cs)
    opts = af.COMMON_OPTION_CHARS
    R = SFT()
    s0, f = R.new(), R.new()
    R.start, R.final = {s0}, {f}
    M = sfa.SNFA()
    m0, mf = M.new(), M.new()
    M.start, M.final = {m0}, {mf}
    node = {}                                   # (o, prefix) -> (R state, M state)
    emit = {}                                   # outputs -> emitting state

    def guard(ch, first, o):
        g = CharSet.of(ch) if cs else _lower_preimage(ch)
        if first and o == "":
            g = cs_minus(g, CharSet.of(opts))  # the first character would be stripped
        return g

    def get(o, prefix):
        k = (o, prefix)
        if k in node:
            return node[k]
        if prefix == "":
            if o == "":
                st = (s0, m0)
            else:
                st = (R.new(), M.new())
                R.add(s0, CharSet.of(o), ("str", ""), st[0])
                M.add(m0, CharSet.of(o), st[1])
        else:
            pr, pm = get(o, prefix[:-1])
            g = guard(prefix[-1], len(prefix) == 1, o)
            if g.is_empty():
                st = None
            else:
                st = (R.new(), M.new())
                R.add(pr, g, ("str", ""), st[0])
                M.add(pm, g, st[1])
        node[k] = st
        return st

    for key in subs:
        for o in [""] + list(opts):
            if o == "" and key[0] in opts:
                continue                       # the first character would be stripped
            # every prefix must be reachable (no empty guard on the way)
            if any(guard(key[j], j == 0, o).is_empty() for j in range(len(key))):
                continue
            end = get(o, key)
            for sfx in [""] + list(af.VALUE_CHARS):
                if sfx == "" and key[-1] in af.VALUE_CHARS:
                    continue                   # the last character would be stripped
                rep = o + key + sfx
                assert shorthand_norm(rep, cs) == key
                outs = shorthand_outputs(rep, subs, cs)
                if sfx:
                    r1, m1 = R.new(), M.new()
                    R.add(end[0], CharSet.of(sfx), ("str", ""), r1)
                    M.add(end[1], CharSet.of(sfx), m1)
                else:
                    r1, m1 = end
                # keys with the same outputs (all spellings of one command, typically) share
                # one emitting state
                outs = tuple(outs)
                if outs not in emit:
                    emit[outs] = R.new()
                    for out in outs:
                        R.add(emit[outs], None, ("str", out), f)
                R.add(r1, None, ("str", ""), emit[outs])
                M.add_eps(m1, mf)
    return _with_coin(R, M, forced)


# ============================================================================ UrlTransformer
URL_KEYWORDS = ("debug", "system32", "compile", "winsxs", "temp", "update")


def url_supported(params) -> bool:
    return not _af()._flag(params.get("LeaveOutProtocol"))


def url_steps(params) -> list:
    """The enabled rewrites, in GenerateOutput's order."""
    flag = _af()._flag
    return [k for k in ("PathTraversal", "LeaveOutDoubleSlashes", "SubstituteSlashes", "IpToHex")
            if flag(params.get(k))]


def sft_url_traversal(forced: bool) -> SFT:
    """``replace(/([^/])([/])([^/])/g, ...)``: at each match ``a / c`` (leftmost, non-overlapping),
    with CoinFlip(p), the slash is followed by one or more ``kw/../``. The pattern reads UTF-16
    code units: after an astral ``c`` only its high surrogate is consumed, so its low surrogate
    can start the next match."""
    T = SFT()
    scan, nm, nms = T.new(), T.new(), T.new()
    T.start = {scan}
    T.final = {scan, nm, nms}
    sl = CharSet.of("/")
    nsl = cs_minus(ANY, sl)
    nsl_bmp = cs_and(nsl, BMP)
    a_, c_ = T.new(), T.new()
    for st in (scan, nm):
        T.add(st, sl, ("copy",), scan if st == scan else nms)
        T.add(st, nsl, ("copy",), nm)          # not a match start (verified by nm / nms)
        T.add(st, nsl, ("copy",), a_)          # a match starts here
    if not forced:
        T.add(a_, sl, ("copy",), c_)
    mid, loop = T.new(), T.new()
    T.add(a_, sl, ("str", "/"), mid)
    for kw in URL_KEYWORDS:
        o = kw + "/../"
        T.add(mid, None, ("str", o), loop)
        T.add(loop, None, ("str", o), loop)
    T.add(loop, None, ("str", ""), c_)
    T.add(c_, nsl_bmp, ("copy",), scan)        # c consumed; the scan resumes after it
    # an astral c: only its high surrogate was consumed; its low surrogate, a non-slash, may
    # or may not start the next match
    T.add(c_, ASTRAL, ("copy",), nm)
    T.add(c_, ASTRAL, ("copy",), a_)
    T.add(nms, sl, ("copy",), scan)            # a non-slash here would have made a match
    return T


def sft_leave_out_double_slashes(forced: bool) -> SFT:
    """``replace(/\\:\\/\\//, ":/")`` with CoinFlip(p): the first ``://`` loses a slash. The
    pattern does not overlap itself, so its first occurrence follows a prefix without one."""
    R = SFT()
    q0, q1, q2, m1, m2, c = (R.new() for _ in range(6))   # q_i: KMP state of the prefix
    R.start, R.final = {q0}, {c}
    col, sl = CharSet.of(":"), CharSet.of("/")
    other = cs_minus(ANY, CharSet.of(":/"))
    for q in (q0, q1, q2):                     # the prefix contains no '://'
        R.add(q, col, ("copy",), q1)
        R.add(q, other, ("copy",), q0)
    R.add(q0, sl, ("copy",), q0)
    R.add(q1, sl, ("copy",), q2)
    # the first occurrence (it cannot overlap the prefix: '://' has no border)
    for q in (q0, q1, q2):
        R.add(q, col, ("copy",), m1)
    R.add(m1, sl, ("copy",), m2)
    R.add(m2, sl, ("str", ""), c)
    R.copy_loop(c)
    match = _lang(_star(ANY), "://", _star(ANY))
    return _with_coin(R, match, forced)


def sft_url_substitute_slashes(forced: bool) -> SFT:
    """``/\\/+/g`` with an exec loop: each maximal run of '/' becomes as many backslashes with
    CoinFlip(p) (the replacement keeps the length, so the scan positions are unaffected)."""
    T = SFT()
    out, keep, swap = T.new(), T.new(), T.new()
    T.start = {out}
    T.final = {out, keep, swap}
    sl, nsl = CharSet.of("/"), cs_minus(ANY, CharSet.of("/"))
    for st in (out, keep, swap):
        T.add(st, nsl, ("copy",), out)
    for st in (out,):
        if not forced:
            T.add(st, sl, ("copy",), keep)
        T.add(st, sl, ("str", "\\"), swap)
    T.add(keep, sl, ("copy",), keep)
    T.add(swap, sl, ("str", "\\"), swap)
    return T


# ---------------------------------------------------------------------------------- IpToHex
# ``content.match('(?:[0-9]{1,3}\.){3}[0-9]{1,3}')``: the pattern is a string literal, in which
# "\." is just ".", so the separators are any code unit but a line terminator. An astral
# character can never take part (a separator is one code unit and is followed by a digit, which
# a low surrogate is not), so on code points a separator is a BMP non-line-terminator.
_IP_RE_SRC = None


def _ip_re():
    global _IP_RE_SRC
    if _IP_RE_SRC is None:
        sep = "[^" + "".join(re.escape(c) for c in _af().LINE_TERMINATORS) + "\U00010000-\U0010FFFF]"
        _IP_RE_SRC = re.compile("(?:[0-9]{1,3}" + sep + "){3}[0-9]{1,3}")
    return _IP_RE_SRC


IP_MAX = 999 * (256 ** 3 + 256 ** 2 + 256 + 1)


def ip_value(m: str) -> Optional[int]:
    """The ``Decimal`` the modifier computes for the matched text, or None for NaN."""
    parts = m.split(".")
    if len(parts) < 4:
        return None                            # Decimals[3] is undefined
    d = [int(re.match(r"[0-9]+", p).group()) for p in parts[:4]]
    return d[3] + d[2] * 256 + d[1] * 256 ** 2 + d[0] * 256 ** 3


def ip_outputs(content: str) -> list:
    """The contents IpToHex can write when its coin flip succeeds (unchanged without a match)."""
    mo = _ip_re().search(content)
    if mo is None:
        return [content]
    v = ip_value(mo.group())
    dec = "NaN" if v is None else str(v)
    hx = "0xNaN" if v is None else "0x" + format(v, "x")
    pre, post = content[:mo.start()], content[mo.end():]
    return list(dict.fromkeys([pre + dec + post, pre + hx + post]))


def _ip_shape_lang() -> SNFA:
    g = sfa.union(*[sfa.seq([DIGIT] * k) for k in (1, 2, 3)])
    sep = sfa.charset_lang(cs_minus(BMP, _lt()))
    return sfa.concat(g, sep, g, sep, g, sep, g)


def _number_lang() -> SNFA:
    dec = sfa.union(*[sfa.seq([DIGIT] * k) for k in range(1, 12)])
    hx = sfa.concat(sfa.literal("0x"), sfa.union(*[sfa.seq([HEXDIGIT] * k) for k in range(1, 10)]))
    return sfa.union(dec, hx, sfa.literal("NaN"), sfa.literal("0xNaN"))


def _spellings(d: int, k: int) -> Optional[str]:
    s = str(d)
    return s.rjust(k, "0") if len(s) <= k else None


class IpToHexSFT(SFT):
    """A transducer for a superset of IpToHex (any dotted-quad-shaped factor replaced by any
    number), with the exact inverse and forward images of a word for membership checks."""
    __slots__ = ("forced", "trigger")
    inexact = True

    def __init__(self, forced: bool):
        super().__init__()
        self.forced = forced
        self.trigger = sfa.concat(sfa.any_string(), _ip_shape_lang(), sfa.any_string())
        # identity, or: prefix, shape (erased), a number, suffix
        p, f = self.new(), self.new()
        self.start, self.final = {p}, {p, f}
        self.copy_loop(p)
        self.copy_loop(f)
        shape = sfa.remove_eps(_ip_shape_lang())
        num = sfa.remove_eps(_number_lang())
        base = len(self)
        for _ in range(len(shape.trans)):
            self.new()
        for s in shape.start:
            self.add(p, None, ("str", ""), base + s)
        for s, row in enumerate(shape.trans):
            for cs, t in row:
                self.add(base + s, cs, ("str", ""), base + t)
        nbase = len(self)
        for _ in range(len(num.trans)):
            self.new()
        for s in shape.final:
            for t in num.start:
                self.add(base + s, None, ("str", ""), nbase + t)
        for s, row in enumerate(num.trans):
            for cs, t in row:
                self.add(nbase + s, None, ("set", cs), nbase + t)
        for s in num.final:
            self.add(nbase + s, None, ("str", ""), f)

    # exact semantics on words
    def word_image(self, y: str) -> SNFA:
        outs = ip_outputs(y)
        has = _ip_re().search(y) is not None
        words = set(outs) if has else {y}
        if not self.forced:
            words.add(y)
        return sfa.union(*[sfa.literal(w) for w in sorted(words)])

    def word_preimage(self, x: str) -> SNFA:
        """{w : x in IpToHex(w)}, exactly."""
        rx = _ip_re()
        parts = []
        if not self.forced or rx.search(x) is None:
            parts.append(sfa.literal(x))
        n = len(x)
        for i in range(n):
            for j in range(i + 1, min(n, i + 13) + 1):
                t = x[i:j]
                pre, post = x[:i], x[j:]
                ms = self._candidates(t, pre, post)
                if ms is not None:
                    parts.append(sfa.concat(sfa.literal(pre), ms, sfa.literal(post)))
        return sfa.union(*parts) if parts else sfa.empty_lang()

    @staticmethod
    def _greedy_ok(pre, m_rep, post) -> bool:
        mo = _ip_re().search(pre + m_rep + post)
        return mo is not None and mo.start() == len(pre) and mo.end() == len(pre) + len(m_rep)

    def _candidates(self, t: str, pre: str, post: str) -> Optional[SNFA]:
        """The matched texts m with ``t`` the modifier's output for m, at this position
        (leftmost and priority-first match), as a language; None if there are none."""
        vecs = [(a, b, c, d) for a in (1, 2, 3) for b in (1, 2, 3) for c in (1, 2, 3) for d in (1, 2, 3)]
        if t in ("NaN", "0xNaN"):
            dig = sfa.charset_lang(DIGIT)
            nondig = cs_minus(cs_minus(BMP, _lt()), DIGIT)
            out = []
            for v in vecs:
                for typing in range(8):                # bit k: separator k is a digit
                    seps = [(typing >> k) & 1 for k in range(3)]
                    rep = "".join("0" * v[k] + (("5" if seps[k] else "a") if k < 3 else "")
                                  for k in range(4))
                    if not self._greedy_ok(pre, rep, post):
                        continue
                    groups = [sfa.seq([DIGIT] * v[k]) for k in range(4)]
                    sepl = [dig if seps[k] else sfa.charset_lang(nondig) for k in range(3)]
                    if not any(seps):                  # NaN needs a separator other than '.'
                        no_dot = sfa.charset_lang(cs_minus(nondig, CharSet.of(".")))
                        anyn = sfa.charset_lang(nondig)
                        variants = [[no_dot if k == j else anyn for k in range(3)] for j in range(3)]
                    else:
                        variants = [sepl]
                    for sv in variants:
                        out.append(sfa.concat(groups[0], sv[0], groups[1], sv[1], groups[2], sv[2],
                                              groups[3]))
            return sfa.union(*out) if out else None
        if re.fullmatch(r"0|[1-9][0-9]*", t):
            val = int(t)
        elif re.fullmatch(r"0x(?:0|[1-9a-f][0-9a-f]*)", t):
            val = int(t[2:], 16)
        else:
            return None
        if val > IP_MAX:
            return None
        ok_vecs = [v for v in vecs if self._greedy_ok(pre, ".".join("0" * k for k in v), post)]
        if not ok_vecs:
            return None
        words = set()
        for d0 in range(0, 1000):
            r0 = val - d0 * 256 ** 3
            if r0 < 0:
                break
            for d1 in range(max(0, (r0 - 999 * 257) // 65536), min(999, r0 // 65536) + 1):
                r1 = r0 - d1 * 65536
                for d2 in range(max(0, (r1 - 999) // 256), min(999, r1 // 256) + 1):
                    d3 = r1 - d2 * 256
                    if not 0 <= d3 <= 999:
                        continue
                    ds = (d0, d1, d2, d3)
                    for v in ok_vecs:
                        sp = [_spellings(ds[k], v[k]) for k in range(4)]
                        if None not in sp:
                            words.add(".".join(sp))
        if not words:
            return None
        return sfa.union(*[sfa.literal(w) for w in sorted(words)])


def sft_ip_to_hex(forced: bool) -> IpToHexSFT:
    return IpToHexSFT(forced)
