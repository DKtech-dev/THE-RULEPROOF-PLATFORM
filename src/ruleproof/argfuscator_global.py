"""ArgFuscator's whole generator as one rational relation on command lines.

Research extension (obfuscation-robustness); not part of the submitted system.

:mod:`ruleproof.argfuscator` builds ``tau(c)`` for one *given* command ``c``: it tokenises and
types ``c`` concretely, then applies per-token transducers. To decide properties of *every*
command a rule matches -- universal robustness, and the certified repair of a rule -- the
tokeniser and the typing must themselves be symbolic. This module expresses the generator as a
composition of rational relations over command lines,

    tau = Erase o D_Sed_n o ... o D_Sed_1 o D_RandomCase o D_Quote o D_OptionChar o D_CharInsertion
          o Filter_TypeOK o Tok

where

* ``Tok`` is a symbolic transducer that reproduces ``Modifier.CommandTokenise`` exactly -- the
  JavaScript ``trim``, separation at spaces outside quotes, the value-character split with its
  one-character look-ahead, the known two-character-option split -- on the *faithful* domain
  (commands the generator does not re-spell; :func:`ruleproof.argfuscator.faithful`), and emits
  each token between an *open* marker carrying a guessed type and a
  *close* marker carrying the separator the GUI will print after it;
* ``Filter_TypeOK`` is a regular language over marked strings that keeps exactly the correct
  type guesses. ArgFuscator types a token with regular expressions applied to the token *after*
  quote-pair stripping (``replace(/(['"])(.*?)\\1/g, '$2')``), so each test is pulled back through
  an exact transducer for that rewriting;
* ``D_m`` applies modifier ``m``'s per-token transducer inside the tokens whose type ``m``
  applies to, and ``Erase`` removes the markers and prints the separators.

The image of a regular language under each stage is regular, so ``tau(L)`` is a regular
language that RuleProof's product engine can reason about. Markers are code points of the
Supplementary Private Use Area-A, outside the domain of commands (Basic Multilingual Plane,
without surrogates).

The construction is checked by differential testing against the per-command closure
(tests/test_argfuscator_global.py): the true marking of a command is always admissible, and the
modifier and erasing stages applied to it reproduce the per-command closure exactly (with Sed's
over-approximation in both); that closure is itself tested against an enumerative
transliteration of the generator. Because the typing and, for Sed, the search positions are
over-approximated, every counterexample found with this relation is re-checked with the exact
per-command closure before it is reported (:mod:`ruleproof.universal`).
"""
from __future__ import annotations

from functools import lru_cache

from .charset import CharSet
from . import sfa
from .sfa import SFT, SNFA, ANY, cs_and, cs_minus, cs_or
from . import argfuscator as af

TYPES = ("command", "argument", "value", "path", "url", "disabled")
OPEN = {k: chr(0xF0000 + i) for i, k in enumerate(TYPES)}
CLOSE_SP, CLOSE_NONE, CLOSE_LAST = chr(0xF0010), chr(0xF0011), chr(0xF0012)
MARKS = CharSet.of("".join(OPEN.values()) + CLOSE_SP + CLOSE_NONE + CLOSE_LAST)
OPENS = CharSet.of("".join(OPEN.values()))
CLOSES = CharSet.of(CLOSE_SP + CLOSE_NONE + CLOSE_LAST)
BMP = CharSet([(0, 0xD7FF), (0xE000, 0xFFFF)])
# Token content after the modifiers: commands are BMP, but Sed may write astral characters.
CONTENT = cs_minus(CharSet([(0, 0xD7FF), (0xE000, 0x10FFFF)]), MARKS)

SEP = af.SEPARATION_CHAR
VC = af.VALUE_CHARS
QUOTES = af.QUOTE_CHARS
TRIM = CharSet.of(af.JS_TRIM)
LT = CharSet.of(af.LINE_TERMINATORS)


def _cs(chars):
    return CharSet.of(chars)


def _lit(s):
    return sfa.literal(s)


# =============================================================================== Tok
def _two_char_aliases(args):
    """{second char: value count} for aliases '-x' (first matching Arg, as GetArgDetails)."""
    out = {}
    for a in args:
        for al in a.aliases:
            if len(al) == 2 and al[0] == "-" and al[1] not in out:
                out[al[1]] = None
    for c in list(out):
        d = af._arg_details(args, "-" + c)
        out[c] = d.value_count
    return out


def _partition(args):
    """A partition of the BMP into classes on which the tokeniser behaves uniformly."""
    special = [_cs(SEP), _cs("="), _cs(":"), _cs('"'), _cs("'"), _cs("\\"), _cs("/"), _cs("-"),
               cs_minus(TRIM, _cs(SEP))]
    for c in _two_char_aliases(args):
        special.append(_cs(c))
    parts = sfa.minterms(special + [BMP])
    return [p for p in parts if not cs_and(p, BMP).is_empty()]


def admissible_types(prev_vc: bool, first: str, dis_ok: bool) -> list:
    """Types a non-first token may carry in the over-approximated typing, from the character it
    starts with and whether the previous token ends with a value character.

    ArgFuscator's base type is 'value' after a value character, else 'argument' iff the
    quote-stripped token starts with an option character -- which, unless the raw token starts
    with a quote, is decided by its first character. The WMIC rule can only turn a 'value'
    into 'disabled', and 'disabled' tokens are never modified (``dis_ok`` is False when no
    modelled modifier applies to them), so 'value' subsumes it. The path/url/registry overrides
    are not evaluated: 'path' and 'url' are always admissible."""
    if prev_vc:
        base = ["value"]
    elif first in QUOTES:
        base = ["argument", "value"]
    elif first in af.COMMON_OPTION_CHARS:
        base = ["argument"]
    else:
        base = ["value"]
    extra = ["path", "url"] + (["disabled"] if dis_ok else [])
    return sorted(set(base + extra), key=TYPES.index)


def tok_sft(args=(), dis_ok=False) -> SFT:
    """The tokenising transducer (see module docstring); it also guesses an admissible type for
    every token (:func:`admissible_types`)."""
    aliases = _two_char_aliases(args)
    parts = [cs_and(p, BMP) for p in _partition(args)]
    T = SFT()
    ids = {}
    todo = []

    def sid(key):
        i = ids.get(key)
        if i is None:
            i = ids[key] = T.new()
            todo.append(key)
        return i

    # main-state key: ("M", quote, seen_vc, tc, lastvc, has_tok, need, last_nontrim)
    #   tc in {"e", "d1", "o1", "L"}: empty, '-' only, one other char, two or more chars
    #   need: constraint on the NEXT character of the trimmed string
    #         None | "nbs" (not \\ or /; end allowed) | "bs" (\\ or /) | "nsp" (exists, not SEP)
    #         | "spe" (SEP or end)
    lead = sid(("L",))
    trail = sid(("T",))
    T.start = {lead}
    T.final.add(trail)

    def need_ok(need, ch):
        if need == "nbs":
            return ch not in "\\/"
        if need == "bs":
            return ch in "\\/"
        if need == "nsp":
            return ch != SEP
        if need == "spe":
            return ch == SEP
        return True

    def start_token(has_tok, prev_lastvc, first):
        """Marker strings that open a new token whose first character is ``first``:
        [(out_string, type)] for every admissible type (see :func:`admissible_types`)."""
        if not has_tok:
            return [(OPEN["command"], "command")]
        close = CLOSE_NONE if prev_lastvc else CLOSE_SP
        return [(close + OPEN[k], k) for k in admissible_types(prev_lastvc, first, dis_ok)]

    def moves(key, ch):
        """[(prefix_marker_string, write, suffix_string, newkey)] for reading ch in main state
        key; write is "copy" or None (consume without output)."""
        _, quote, seen_vc, tc, lastvc, has_tok, need, _lnt = key
        if not need_ok(need, ch):
            return []
        seen = seen_vc if tc != "e" else False
        lnt = ch not in af.JS_TRIM
        out = []

        def appended(tc0, quote2, nseen, extra_need_branches):
            """Append ch to the token (opening one if empty); then the known-option check."""
            res = []
            opens = start_token(has_tok, lastvc, ch) if tc0 == "e" else [("", None)]
            for pre, _k in opens:
                ntc = {"e": ("d1" if ch == "-" else "o1"), "d1": "L", "o1": "L", "L": "L"}[tc0]
                new_has = True
                nlastvc = ch in VC
                if tc0 == "d1" and ch in aliases:
                    # the two characters form a known option: the token is closed.
                    # Faithful domain: the split must fall on a word boundary -- the next
                    # character is a separator or the end -- so the generator does not
                    # re-spell the command (see af.faithful). This rules out the '-' re-insertion
                    # for valueless options and the attached-value split for the others.
                    if extra_need_branches != "bs":       # "bs" and "spe" are disjoint
                        res.append((pre, "copy", "",
                                    ("M", quote2, nseen, "e", nlastvc, True, "spe", lnt)))
                    continue
                res.append((pre, "copy", "", ("M", quote2, nseen, ntc, nlastvc, new_has,
                                              extra_need_branches, lnt)))
            return res

        nseen = seen or ch in VC
        if quote is None and ch == SEP:
            # split: close the current token, if any (lazily: its close marker is written when
            # the next token opens, or at the end). Faithful domain: a separator never follows a
            # token ending with a value character (the generator would drop it).
            if has_tok and lastvc:
                return []
            out.append(("", None, "", ("M", None, nseen, "e", lastvc, has_tok, None, lnt)))
            return out
        if quote is None and (not seen) and ch in VC:
            # branch 1: next char is not \\ or / -> split after appending ch
            opens = start_token(has_tok, lastvc, ch) if tc == "e" else [("", None)]
            for pre, _k in opens:
                out.append((pre, "copy", "", ("M", None, nseen, "e", True, True, "nbs", lnt)))
            # branch 2: next char is \\ or / -> ordinary append
            out.extend(appended(tc, None, nseen, "bs"))
            return out
        # ordinary character
        if quote is not None and ch == quote:
            q2 = None
        elif quote is None and ch in QUOTES:
            q2 = ch
        else:
            q2 = quote
        out.extend(appended(tc, q2, nseen, None))
        return out

    def end_ok(key):
        _, quote, seen_vc, tc, lastvc, has_tok, need, lnt = key
        return has_tok and lnt and need in (None, "nbs", "spe")

    while todo:
        key = todo.pop()
        u = ids[key]
        if key == ("L",):
            T.add(u, cs_and(TRIM, BMP), ("str", ""), u)
            init = ("M", None, False, "e", False, False, None, True)
            for p in parts:
                if not cs_minus(p, TRIM).is_empty() and cs_and(p, TRIM).is_empty():
                    _emit(T, u, p, moves(init, chr(p.iv[0][0])), sid)
            continue
        if key == ("T",):
            T.add(u, cs_and(TRIM, BMP), ("str", ""), u)
            continue
        for p in parts:
            _emit(T, u, p, moves(key, chr(p.iv[0][0])), sid)
        if end_ok(key):
            T.add(u, None, ("str", CLOSE_LAST), trail)
    return T


def _emit(T, u, guard, mvs, sid):
    """Add the transitions for a list of moves on input class `guard` from state u."""
    for pre, write, post, nkey in mvs:
        v = sid(nkey)
        cur = u
        if pre:
            mid = T.new()
            T.add(cur, None, ("str", pre), mid)
            cur = mid
        if post:
            mid = T.new()
            T.add(cur, guard, ("copy",) if write == "copy" else ("str", ""), mid)
            T.add(mid, None, ("str", post), v)
        else:
            T.add(cur, guard, ("copy",) if write == "copy" else ("str", ""), v)


# =============================================================================== typing
def strip_sft() -> SFT:
    """``s.replace(/(['"])(.*?)\\1/g, '$2')`` as a functional transducer on BMP strings.

    At a quote character the match either starts here (then the first later occurrence of the
    same quote, before any line terminator, closes it and both are deleted) or no such
    occurrence exists (the quote is kept, and an obligation forbids that quote until the next
    line terminator). Exactly one choice survives for every input."""
    T = SFT()
    ids = {}

    def sid(k):
        if k not in ids:
            ids[k] = T.new()
        return ids[k]
    modes = [None, '"', "'"]
    pends = [frozenset(), frozenset('"'), frozenset("'"), frozenset("\"'")]
    for mode in modes:
        for pend in pends:
            if mode is not None and mode in pend:
                continue
            sid((mode, pend))
    T.start = {sid((None, frozenset()))}
    for (mode, pend), u in list(ids.items()):
        if mode is None:
            T.final.add(u)
        plain = cs_minus(BMP, cs_or(_cs(QUOTES), LT))
        if mode is None:
            T.add(u, plain, ("copy",), u)
            T.add(u, LT, ("copy",), sid((None, frozenset())))
            for q in QUOTES:
                if q in pend:
                    continue
                T.add(u, _cs(q), ("str", ""), sid((q, pend)))
                T.add(u, _cs(q), ("copy",), sid((None, pend | {q})))
        else:
            T.add(u, plain, ("copy",), u)
            T.add(u, _cs(mode), ("str", ""), sid((None, pend)))
            other = QUOTES.replace(mode, "")
            if other not in pend:
                T.add(u, _cs(other), ("copy",), u)
    return T


def invert(T: SFT) -> SFT:
    """Inverse of a transducer whose outputs are copy, ("str", "") on a guard, or a set/1-char
    string on an epsilon guard."""
    R = SFT()
    for _ in range(len(T)):
        R.new()
    R.start, R.final = set(T.start), set(T.final)
    for s, row in enumerate(T.trans):
        for guard, out, t in row:
            if out[0] == "copy":
                R.add(s, guard, ("copy",), t)
            elif out[0] == "str" and out[1] == "" and guard is not None:
                R.add(s, None, ("set", guard), t)
            elif out[0] == "str" and out[1] == "" and guard is None:
                R.add(s, None, ("str", ""), t)
            elif out[0] == "str" and guard is None and len(out[1]) == 1:
                R.add(s, _cs(out[1]), ("str", ""), t)
            elif out[0] == "set" and guard is None:
                R.add(s, out[1], ("str", ""), t)
            else:
                raise ValueError(f"cannot invert output {out!r}")
    return R


def _ci_ascii(word):
    return sfa.seq([CharSet.of(c.lower() + c.upper()) if c.isalpha() else _cs(c) for c in word])


def _star(cs):
    return sfa.star(sfa.charset_lang(cs))


def _plus(cs):
    return sfa.plus(sfa.charset_lang(cs))


ALNUM = CharSet([(ord("a"), ord("z")), (ord("A"), ord("Z")), (ord("0"), ord("9"))])
ALPHA = CharSet([(ord("a"), ord("z")), (ord("A"), ord("Z"))])
DIG = CharSet([(ord("0"), ord("9"))])


def _predicates():
    """Regular languages over the *stripped* token text for each typing test (JS semantics)."""
    S = BMP
    U = _star(S)
    not_bs = cs_minus(S, _cs("\\"))
    not_lgc = cs_minus(S, _cs("<>:"))
    win1 = sfa.concat(
        sfa.union(sfa.concat(_lit("\\\\"), _plus(not_bs)),
                  sfa.concat(sfa.charset_lang(ALPHA), _lit(":")),
                  sfa.concat(_lit("."), sfa.charset_lang(_cs("\\/")))),
        sfa.opt(sfa.concat(sfa.plus(sfa.concat(_lit("\\"), _plus(not_bs))), _lit("\\"))),
        _star(not_lgc))
    win2 = sfa.concat(_plus(not_lgc), _lit("."), sfa.charset_lang(ALNUM),
                      sfa.charset_lang(ALNUM), sfa.opt(sfa.charset_lang(ALNUM)),
                      sfa.opt(sfa.charset_lang(ALNUM)))
    lin_a = cs_or(ALNUM, _cs("-_ ."))
    lin1 = sfa.concat(_lit("/"), _plus(lin_a), _lit("/"), _plus(cs_or(lin_a, _cs("/"))))
    lin2 = sfa.concat(_lit("~/"), U)
    paths = sfa.union(win1, win2, lin1, lin2, _lit("/tmp"), _lit("-"))
    reg = sfa.concat(sfa.union(*[_ci_ascii(w) for w in (
        "HKLM", "HKCC", "HKCR", "HKCU", "HKU", "HKEY_LOCAL_MACHINE", "HKEY_CURRENT_CONFIG",
        "HKEY_CLASSES_ROOT", "HKEY_CURRENT_USER", "HKEY_USERS")]), U)
    o12 = sfa.opt(sfa.charset_lang(_cs("12")))
    od = sfa.opt(sfa.charset_lang(DIG))
    octet = sfa.concat(o12, od, sfa.charset_lang(DIG))
    ipv4 = sfa.concat(octet, _lit("."), octet, _lit("."), octet, _lit("."), octet)
    url = sfa.union(sfa.concat(_lit("http:"), U), sfa.concat(_lit("https:"), U),
                    sfa.concat(U, ipv4, U))
    opt = sfa.concat(sfa.charset_lang(_cs(af.COMMON_OPTION_CHARS)), U)
    return {"paths": paths, "reg": reg, "url": url, "opt": opt, "all": U}


@lru_cache(maxsize=1)
def type_languages():
    """Languages over RAW token text (preimages under quote stripping):
    url, path, reg (registry, not url), rest_opt, rest_nopt (rest = none of the overrides)."""
    P = _predicates()
    inv = invert(strip_sft())
    mz = sfa.minimize

    def pre(L):
        return mz(sfa.image(mz(L), inv))
    U, R, W, O = pre(P["url"]), pre(P["reg"]), pre(P["paths"]), pre(P["opt"])
    allb = mz(P["all"])
    notU = mz(sfa.intersect(allb, sfa.complement(U)))
    R_ = mz(sfa.intersect(R, notU))
    notUR = mz(sfa.intersect(notU, sfa.complement(R)))
    W_ = mz(sfa.intersect(W, notUR))
    rest = mz(sfa.intersect(notUR, sfa.complement(W)))
    rest_opt = mz(sfa.intersect(rest, O))
    rest_nopt = mz(sfa.intersect(rest, sfa.complement(O)))
    return {"url": U, "path": W_, "reg": R_, "rest": rest, "rest_opt": rest_opt,
            "rest_nopt": rest_nopt}


def content_language(k, prev_vc, wmic0, dis_seen, prev_type):
    """Raw contents of a non-first token that ArgFuscator types ``k`` in this context."""
    L = type_languages()
    cond_dis = wmic0 and not dis_seen and not (prev_type == "argument" and prev_vc)
    base = L["rest"] if prev_vc else L["rest_nopt"]
    if k == "url":
        return L["url"]
    if k == "path":
        return L["path"]
    if k == "disabled":
        return sfa.union(L["reg"], base) if cond_dis else L["reg"]
    if k == "value":
        return sfa.empty_lang() if cond_dis else base
    if k == "argument":
        return sfa.empty_lang() if prev_vc else L["rest_opt"]
    return sfa.empty_lang()


def _first_token_language(tool):
    """Token 0 contents that invoke `tool` (basename, optionally quoted, ASCII case-insensitive;
    with or without .exe)."""
    names = sfa.union(_ci_ascii(tool), _ci_ascii(tool + ".exe")) if not tool.endswith(".exe") \
        else sfa.union(_ci_ascii(tool), _ci_ascii(tool[:-4]))
    dirpart = sfa.opt(sfa.concat(_star(BMP), sfa.charset_lang(_cs("\\/"))))
    bare = sfa.concat(dirpart, names)
    return sfa.union(bare, sfa.concat(_lit('"'), bare, _lit('"')))


@lru_cache(maxsize=1)
def option_lead_language():
    """Raw token texts whose quote-stripped form starts with an option character (exact)."""
    inv = invert(strip_sft())
    return sfa.minimize(sfa.image(sfa.minimize(_predicates()["opt"]), inv))


def type_ok(profile: "af.ToolProfile", tool=None) -> SNFA:
    """Domain filter on marked strings: the first token invokes ``tool`` (if given) and no token
    triggers the CharacterInsertion artefact. (Types are already admissible by construction of
    :func:`tok_sft`; separators are consistent by construction.)"""
    art = sfa.minimize(_artefact_language(profile))
    tok0 = sfa.minimize(sfa.intersect(_first_token_language(tool) if tool else _star(BMP),
                                      sfa.complement(art)))
    other = sfa.minimize(sfa.intersect(_star(BMP), sfa.complement(art)))
    m = SNFA()
    s0, a0, b0, fin = m.new(), m.new(), m.new(), m.new()
    m.start, m.final = {s0}, {fin}
    m.add(s0, _cs(OPEN["command"]), a0)
    _embed(m, tok0, a0, b0)
    m.add(b0, _cs(CLOSE_LAST), fin)
    c0, d0 = m.new(), m.new()
    m.add(b0, _cs(CLOSE_SP + CLOSE_NONE), c0)
    m.add(c0, cs_minus(OPENS, _cs(OPEN["command"])), d0)
    _embed(m, other, d0, b0)
    return sfa.remove_eps(m)


def _embed(m: SNFA, L: SNFA, src: int, dst: int):
    """Splice a copy of L between src and dst (epsilon in, epsilon out)."""
    L = sfa.remove_eps(L)
    mp = {}
    for s in range(len(L)):
        mp[s] = m.new()
    for s in range(len(L)):
        for cs, t in L.trans[s]:
            m.add(mp[s], cs, mp[t])
    for s in L.start:
        m.add_eps(src, mp[s])
    for s in L.final:
        m.add_eps(mp[s], dst)


def _artefact_language(profile) -> SNFA:
    offs = [af._offset(p) for n, p in profile.ordered()
            if n == "CharacterInsertion" and af._probability(p) > 0]
    if not offs:
        return sfa.empty_lang()
    k = offs[0]
    if k < 2:
        return sfa.empty_lang()
    # option char, then 0..k-2 chars, then a value char (length 2..k)
    mids = [sfa.seq([BMP] * j) for j in range(0, k - 1)]
    return sfa.concat(sfa.charset_lang(_cs(af.COMMON_OPTION_CHARS)), sfa.union(*mids),
                      sfa.charset_lang(_cs(VC)))


# =============================================================================== modifiers
def dispatch(T: SFT, applies) -> SFT:
    """Apply T inside every token whose open marker's type is in `applies`; copy the rest."""
    D = SFT()
    outside = D.new()
    copyin = D.new()
    D.start = {outside}
    D.final = {outside}
    base = len(D)
    for _ in range(len(T)):
        D.new()
    D.add(outside, CLOSES, ("copy",), outside)
    D.add(copyin, CONTENT, ("copy",), copyin)
    D.add(copyin, CLOSES, ("copy",), outside)
    for k in TYPES:
        if k in applies:
            entry = D.new()
            D.add(outside, _cs(OPEN[k]), ("copy",), entry)
            for s in T.start:
                D.add(entry, None, ("str", ""), base + s)
        else:
            D.add(outside, _cs(OPEN[k]), ("copy",), copyin)
    for s, row in enumerate(T.trans):
        for guard, out, t in row:
            g = cs_and(guard, CONTENT) if guard is not None else None
            D.add(base + s, g, out, base + t)
        if s in T.final:
            D.add(base + s, CLOSES, ("copy",), outside)
    return D


def erase_sft() -> SFT:
    E = SFT()
    s = E.new()
    E.start = E.final = {s}
    E.add(s, CONTENT, ("copy",), s)
    E.add(s, OPENS, ("str", ""), s)
    E.add(s, _cs(CLOSE_SP), ("str", " "), s)
    E.add(s, _cs(CLOSE_NONE + CLOSE_LAST), ("str", ""), s)
    return E


REDUCE_ABOVE = 2_000     # states; larger stage images are reduced before the next stage


class GlobalModel:
    """tau for one ArgFuscator tool profile, on whole languages of command lines."""

    _CACHE = {}

    @classmethod
    def of(cls, profile, tool=None):
        """Shared instance per (profile object, tool): building the transducers is the costly
        part and they do not depend on the language analysed."""
        key = (id(profile), tool)
        hit = cls._CACHE.get(key)
        if hit is None or hit[0] is not profile:
            hit = cls._CACHE[key] = (profile, cls(profile, tool))
        return hit[1]

    def __init__(self, profile: "af.ToolProfile", tool: str = None):
        self.profile = profile
        self.tool = tool
        trs = profile.transducers(over=True)
        dis_ok = any("disabled" in applies for _, applies, _ in trs)
        self.tok = tok_sft(profile.args, dis_ok)
        self.typeok = type_ok(profile, tool)
        # Sed statements by their over-approximation (one state each): counterexamples are
        # re-checked with the exact per-command closure before they are reported.
        self.stages = [(name, dispatch(T, applies)) for name, applies, T in trs]
        self.erase = erase_sft()

    def marked(self, L: SNFA) -> SNFA:
        """Correctly tokenised and typed markings of the commands in L (within the domain)."""
        return sfa.intersect(sfa.image(sfa.intersect(L, sfa.any_string(BMP)), self.tok), self.typeok)

    def chain(self, L: SNFA, multi_flip: str = "over") -> list:
        """[marked, after each modifier ..., erased]. With ``multi_flip="over"`` the case flips
        that output several characters are over-approximated by one shared gadget (smaller
        automata; a counterexample may then have no original); "exact" keeps them exact."""
        langs = [self.marked(L)]
        for _, D in self.stages:
            img = sfa.image(langs[-1], D, multi_flip=multi_flip)
            if len(img) > REDUCE_ABOVE:
                img = sfa.reduce(img, rounds=1)     # same language, often much smaller
            langs.append(img)
        langs.append(sfa.image(langs[-1], self.erase))
        return langs

    def image(self, L: SNFA) -> SNFA:
        """tau(L) for the commands of L in the domain: every output of the generator."""
        return self.chain(L)[-1]

    def preimage(self, L: SNFA, langs: list, x: str):
        """An original command c in L (in the domain) with x in tau(c), or None."""
        ts = [D for _, D in self.stages] + [self.erase]
        ch = sfa.chain_preimage(langs, ts, x)
        if ch is None:
            return None
        return sfa.preimage_witness(sfa.intersect(L, sfa.any_string(BMP)), self.tok, ch[0])


# =============================================================================== local relation
def _one_state():
    T = SFT()
    q = T.new()
    T.start, T.final = {q}, {q}
    T.add(q, ANY, ("copy",), q)
    return T, q


def normalise_sft() -> SFT:
    """A superset of the generator's re-spelling of an in-domain command (``collapsed``):
    leading and trailing JavaScript whitespace removed, a run of spaces kept or collapsed; or
    the command unchanged."""
    T = SFT()
    lead, mid, sp, tail, same = T.new(), T.new(), T.new(), T.new(), T.new()
    T.start = {lead, same}                       # same: the command itself (in tau by definition)
    T.final = {lead, mid, sp, tail, same}
    T.add(same, ANY, ("copy",), same)
    T.add(lead, TRIM, ("str", ""), lead)
    T.add(lead, cs_minus(ANY, TRIM), ("copy",), mid)
    for s in (mid, sp):
        T.add(s, cs_minus(ANY, _cs(SEP)), ("copy",), mid)
        T.add(s, _cs(SEP), ("copy",), sp)
        T.add(s, TRIM, ("str", ""), tail)
    T.add(sp, _cs(SEP), ("str", ""), sp)
    T.add(tail, TRIM, ("str", ""), tail)
    return T


def _local_paths(params) -> SFT:
    """FilePathTransformer anywhere: a slash may become the other one (SubstituteSlashes) and be
    followed by more slashes (ExtraSlashes) and traversal segments (PathTraversal)."""
    T, q = _one_state()
    sub = af._flag(params.get("SubstituteSlashes"))
    extra = af._flag(params.get("ExtraSlashes"))
    trav = af._flag(params.get("PathTraversal"))
    if af._flag(params.get("ValidFilePaths")) and trav:
        # the prefix is added in front of a token that starts with '/': anywhere, superset
        for pre in af.PATH_KEYWORDS_NIX:
            T.add(q, None, ("str", pre + "/.." * pre.count("/")), q)
        trav = False
    after = T.new()
    for b in "\\/":
        outs = {b} | ({"/" if b == "\\" else "\\"} if sub else set())
        for o in outs:
            T.add(q, _cs(b), ("str", o), after)
    # slashes written after the original one (traversal segments, extra slashes): either kind
    # (substitution acts on traversal output, and extra slashes repeat a possibly swapped one)
    S = _cs("\\/")

    def slashes(x, y):
        """x -> y writing one slash, or a run of them with ExtraSlashes (which also acts on
        the windows of the traversal text)."""
        r = T.new()
        T.add(x, None, ("set", S), r)
        if extra:
            T.add(r, None, ("set", S), r)
        T.add(r, None, ("str", ""), y)
    if extra:
        T.add(after, None, ("set", S), after)
    if trav:
        for pre in list(af.PATH_KEYWORDS) + [""]:
            a = T.new()
            T.add(after, None, ("str", pre), a)
            if pre:
                b, c = T.new(), T.new()
                slashes(a, b)
                T.add(b, None, ("str", ".."), c)
                slashes(c, after)
            else:
                b = T.new()
                T.add(a, None, ("str", "."), b)
                slashes(b, after)
    T.add(after, None, ("str", ""), q)
    return T


def _local_factors(T: SFT) -> SFT:
    """A token-level rewrite applied to any set of disjoint factors of the command: each token
    is a factor, and a token the rewrite leaves alone is copied, so this contains the
    token-level relation whatever the tokenisation and typing."""
    L = SFT()
    q = L.new()
    L.start, L.final = {q}, {q}
    L.add(q, ANY, ("copy",), q)
    base = len(L)
    for _ in range(len(T)):
        L.new()
    for s, row in enumerate(T.trans):
        for g, o, t in row:
            L.add(base + s, g, o, base + t)
    for s in T.start:
        L.add(q, None, ("str", ""), base + s)
    for s in T.final:
        L.add(base + s, None, ("str", ""), q)
    return L


def _local_token_factors(T: SFT, D: SNFA) -> SFT:
    """Like :func:`_local_factors`, but a factor must be able to be a whole token of the
    re-spelled command. ``D`` is a complete DFA for the texts after which a token can start
    (empty, ending with a space, or ending like a token after which the generator writes no
    space: one whose original content ends with a value character). The input is read through
    ``D`` both outside and inside factors; a factor starts at the beginning or in an accepting
    state of ``D``, and ends at the end, before a space, or in an accepting state of ``D`` (it
    can then be glued to the next token). These are necessary conditions for a factor to be a
    token, so the relation still contains the token-level one."""
    d0 = next(iter(D.start))
    nd = len(D)
    L = SFT()
    q_init = L.new()
    copy = [L.new() for _ in range(nd)]
    qe = [L.new() for _ in range(nd)]
    L.start = {q_init}
    L.final = {q_init, *copy, *qe}
    L.add(q_init, None, ("str", ""), copy[d0])
    SP = CharSet.of(" ")
    for d in range(nd):
        for g, e in D.trans[d]:
            L.add(copy[d], g, ("copy",), copy[e])
            if not cs_and(g, SP).is_empty():
                L.add(qe[d], SP, ("copy",), copy[e])
    fac = {}

    def F(s, d):
        k = (s, d)
        if k not in fac:
            fac[k] = L.new()
            todo.append(k)
        return fac[k]
    todo = []
    for d in range(nd):
        if d in D.final:
            for s0 in T.start:
                L.add(copy[d], None, ("str", ""), F(s0, d))
    for s0 in T.start:
        L.add(q_init, None, ("str", ""), F(s0, d0))
    while todo:
        s, d = todo.pop()
        src = fac[(s, d)]
        for g, o, t in T.trans[s]:
            if g is None:
                L.add(src, None, o, F(t, d))
                continue
            for h, e in D.trans[d]:
                gh = cs_and(g, h)
                if not gh.is_empty():
                    L.add(src, gh, o, F(t, e))
        if s in T.final:
            L.add(src, None, ("str", ""), copy[d] if d in D.final else qe[d])
    return L


def token_start_dfa(stages) -> SNFA:
    """Complete minimal DFA for the texts after which a token can start: empty, ending with a
    space, or ending like the content of a token whose original content ends with a value
    character, as the local stages ``stages`` (unrestricted factors: a superset of every
    token-level pipeline) can leave it. Typically ``Sigma* V "*``-shaped, two or three states."""
    glued = sfa.concat(sfa.any_string(), sfa.seq([CharSet.of(af.VALUE_CHARS)]))
    for T in stages:
        glued = sfa.reduce(sfa.image(glued, T, multi_flip="over"), rounds=1)
    P = sfa.union(sfa.literal(""), sfa.concat(sfa.any_string(), sfa.literal(" ")), glued)
    return sfa.minimize(P)


class LocalModel:
    """A token-agnostic over-approximation of tau for one profile: each modelled modifier's
    effect allowed anywhere in the command, in the generator's order, after the re-spelling.
    Every token-level step of the generator is a step of the corresponding local relation on
    that token's part of the command, so tau(c) <= LocalModel.image({c}) for every in-domain c
    (checked in tests/test_argfuscator_global.py). Used to prove inclusions cheaply; when it
    fails, the exact relation (GlobalModel) decides."""

    _CACHE = {}

    @classmethod
    def of(cls, profile):
        key = id(profile)
        hit = cls._CACHE.get(key)
        if hit is None or hit[0] is not profile:
            hit = cls._CACHE[key] = (profile, cls(profile))
        return hit[1]

    def __init__(self, profile: "af.ToolProfile"):
        # the token-level rewrites without a dedicated local form (Regex, ReorderArgs, Shorthands,
        # UrlTransformer): the exact per-token transducer on factors that can be whole tokens,
        # at its place in order. The token boundaries need the characters that can end a token
        # glued to the next one (original content ending with a value character): taken from
        # the image of such contents under the model with unrestricted factors.
        late = {}
        for name, _, T in profile.transducers(over=True):
            if name in ("Regex", "ReorderArgs", "Shorthands", "UrlTransformer"):
                late.setdefault(name, []).append(T)
        self.stages = self._build(profile, late, None)
        self.token_start = None
        if late:
            self.token_start = token_start_dfa(self.stages[1:])
            self.stages = self._build(profile, late, self.token_start)

    def _build(self, profile, late, C):
        stages = self.stages = [normalise_sft()]
        for name, p in profile.ordered():
            if not profile._uses(name, p):
                continue
            if name in late:
                self.stages.extend(_local_factors(T) if C is None else _local_token_factors(T, C)
                                   for T in late[name])
            elif name == "CharacterInsertion":
                T, q = _one_state()
                T.add(q, None, ("set", CharSet.of("".join(p.get("Characters", [])))), q)
                self.stages.append(T)
            elif name == "FilePathTransformer":
                self.stages.append(_local_paths(p))
            elif name == "OptionCharSubstitution":
                T, q = _one_state()
                O = CharSet.of("".join(p["OutputOptionChars"]))
                T.add(q, O, ("set", O), q)
                self.stages.append(T)
            elif name == "QuoteInsertion":
                T, q = _one_state()
                T.add(q, _cs('"'), ("str", ""), q)
                T.add(q, None, ("str", '"'), q)
                self.stages.append(T)
            elif name == "RandomCase":
                self.stages.append(af.sft_random_case())
            elif name == "Sed":
                self.stages.extend(af._sed_over_stages(af.sed_statements(p.get("SedStatements"))))
        return stages

    def image(self, L: SNFA, multi_flip: str = "over", max_states=None) -> SNFA:
        """tau_loc(L); with ``max_states``, DFABudget once a stage's image exceeds it."""
        for T in self.stages:
            L = sfa.image(L, T, multi_flip=multi_flip, max_states=max_states)
            if max_states is not None:
                L = sfa.reduce(L)
        return L
