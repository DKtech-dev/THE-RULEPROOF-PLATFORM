"""Exact semantics of ArgFuscator's validated command-line transformations, as regular closures.

Research extension (obfuscation-robustness); not part of the submitted system.

ArgFuscator (Beukema, https://argfuscator.net/, GPL-3.0) publishes per-executable models that
record which command-line transformations leave a tool's behaviour unchanged, validated by its
author against the real binaries, together with the generator that applies them. Its validation
therefore covers exactly the *support* of that generator: every string it can output for a
command under a tool's model. This module reconstructs that support, for the modifiers in the
regular fragment, as a regular language ``tau(c)`` -- the strings the generator can produce from
``c`` -- so that RuleProof can decide whether a rule misses any of them.

Nothing from ArgFuscator is copied or redistributed: this is an independent re-implementation of
the behaviour documented by its source (``src/Types/Modifier.ts`` tokeniser and typing,
``src/Modifiers/*.ts``, and the GUI's application order in ``src/Types/Json.ts``), read at the
pinned commit. Each construction below cites the behaviour it reproduces.

Faithfulness obligations, and how they are discharged (see tests/test_argfuscator.py):

* tokenisation and token typing -- compared with the token types each model declares for its own
  sample command;
* each modifier's closure -- compared in both directions with an exhaustive enumeration of a
  literal transliteration of the modifier's generator on small synthetic commands (every output
  the generator can produce is in the closure, and every closure string up to the bound is an
  output the generator can produce).

Sed (token-level ``s/find/r1|r2/i`` replacements, mostly homoglyphs and option renamings) is
modelled per statement, in statement order: exactly for one-character ``find`` strings (including
the generator's resumption of the search at ``i + len(r) + 1`` in UTF-16 units), and by a sound
over-approximation for longer ones (any disjoint occurrences replaced); every evasion found with
it is re-checked by an independent simulation of the generator (independent/argfuscator-replay).
The adversary is the generator's *well-formed* runs, in which every replacement replaces an
occurrence of its ``find`` string. This excludes one defect of the generator: the first,
case-insensitive search returns an index into ``toUpperCase()`` of the token, which is longer than
the token when a character before the match upper-cases to several (``ß`` -> ``SS``), and the
replacement then overwrites an unrelated character -- a corruption, not an obfuscation the
per-binary validation vouches for. After such a character the model over-approximates.

All ten modifiers are modelled: FilePathTransformer here, Regex, ReorderArgs (SwapLongShortForm),
Shorthands and UrlTransformer in :mod:`ruleproof.argfuscator_mods`. ``set_enabled`` switches
modifiers off for ablations; skipping a modifier is the same as that modifier choosing to change
nothing, an outcome its generator always allows (with probability below 1), so ``tau(c)`` is then
a subset of the generator's support and a robustness verdict holds relative to the enabled
modifiers only.

Domain: commands of Basic-Multilingual-Plane characters with no surrogate code units (JavaScript
iterates UTF-16 code units; on that domain code units and code points coincide).
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Optional

from .charset import CharSet
from . import sfa
from .sfa import SFT, SNFA, ANY, cs_minus, cs_or

COMMON_OPTION_CHARS = "/-"           # Modifier.CommonOptionChars
VALUE_CHARS = "=:"                   # Modifier.ValueChars
QUOTE_CHARS = "\"'"                  # Modifier.QuoteChars
SEPARATION_CHAR = " "                # Modifier.SeparationChar
LINE_TERMINATORS = "\n\r  "   # characters JavaScript '.' does not match

MODELLED = ("CharacterInsertion", "QuoteInsertion", "OptionCharSubstitution", "RandomCase", "Sed",
            "FilePathTransformer", "Regex", "ReorderArgs", "Shorthands", "UrlTransformer")
# The modifiers analyses use; experiments may restrict it (e.g. to the four regular modifiers of
# the earlier evaluation, or the six of the previous one) to measure what a modifier adds.
ENABLED = set(MODELLED)
# Application order. ApplyObfuscation runs the checked options in document order; the options are
# generated from Modifier.Implementations, whose insertion order is the order the decorated classes
# are defined in the deployed bundle (``tsc --project src/ --outfile``): alphabetical by file.
CANONICAL_ORDER = ("CharacterInsertion", "FilePathTransformer", "OptionCharSubstitution",
                   "QuoteInsertion", "RandomCase", "Regex", "ReorderArgs", "Sed", "Shorthands",
                   "UrlTransformer")
# String.prototype.trim: WhiteSpace (incl. Zs and U+FEFF) and LineTerminator.
JS_TRIM = ("\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007"
           "\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff")
NOT_MODELLED = ()
REGULAR4 = ("CharacterInsertion", "OptionCharSubstitution", "QuoteInsertion", "RandomCase")
SIX = REGULAR4 + ("FilePathTransformer", "Sed")
# every token type: ReorderArgs' swap loop does not test the type
ALL_TYPES = frozenset(("command", "argument", "value", "path", "url", "disabled"))


def set_enabled(which: str):
    """Restrict the analysed modifiers: 'all', 'six' (the previous model) or 'regular'."""
    ENABLED.clear()
    ENABLED.update({"all": MODELLED, "six": SIX, "regular": REGULAR4}[which])


def _supported(name: str, params) -> bool:
    """Parameter combinations with an exact model (others: the modifier is skipped and reported)."""
    from . import argfuscator_mods as mods
    if name == "Regex":
        return mods.regex_supported(params)
    if name == "ReorderArgs":
        return mods.reorder_supported(params)
    if name == "UrlTransformer":
        return mods.url_supported(params)
    return True


class OutOfDomain(ValueError):
    """The command or model falls outside the domain on which the closure is exact."""


class ClosureTooLarge(MemoryError):
    """The exact closure of a command exceeds the state budget (see :meth:`ToolProfile.closure`).

    One-character case-insensitive Sed statements make it exponential in the number of
    statements once CharacterInsertion can put any character after the first occurrence: each
    statement contributes one bit of state (whether its case-insensitive first search has
    matched), and the residual languages for different bits differ. Callers then decide with
    the over-approximation and confirm each counterexample with :meth:`ToolProfile.generates`."""


class ClosureInexact(ClosureTooLarge):
    """The exact closure is not built (IpToHex: an arithmetic rewrite); a superset is."""


# Largest token language (states, after reduction) composed exactly through Sed statements.
CLOSURE_MAX_STATES = 2_000


def _probability(params) -> float:
    try:
        return float(params.get("Probability", 0.1))     # ParseProbability: Number(Probability)
    except (TypeError, ValueError):
        return 0.0


def _offset(params) -> int:
    off = params.get("Offset", 0)                        # `Offset || 0`, coerced by slice()
    try:
        return max(0, int(float(off))) if off not in ("", None) else 0
    except (TypeError, ValueError):
        return 0


# -------------------------------------------------------------------------- argument list
@dataclass(frozen=True)
class Arg:
    aliases: tuple
    value_count: int
    redundant: bool = False


def arguments_roundtrip(arguments) -> list:
    """The accepted-arguments list as the GUI actually uses it.

    ApplyTemplate writes ``ArgumentsToTextarea(arguments)`` into a textarea and UpdateTokens reads
    it back with ``TextareaToJson``: each line ``aliases.join(',') + ' ' + ValueCount
    (+ ' r')`` must match ``^\\s*(\\S+)\\s+(\\d+)(\\s+r)?\\s*$`` or it is skipped (an absent
    ValueCount serialises as ``undefined`` and the line is dropped)."""
    out = []
    for a in arguments or []:
        vc = a.get("ValueCount")
        vc_text = "undefined" if vc is None else str(vc)
        line = ",".join(a.get("Arguments", [])) + " " + vc_text + (" r" if a.get("Redundant") else "")
        m = re.match(r"^\s*(\S+)\s+(\d+)(\s+r)?\s*$", line)
        if m:
            out.append(Arg(tuple(m.group(1).split(",")), int(m.group(2)), bool(m.group(3))))
    return out


def _arg_details(args, content: str) -> Optional[Arg]:
    for a in args:                   # Modifier.GetArgDetails: first entry listing the string
        if content in a.aliases:
            return a
    return None


# -------------------------------------------------------------------------- tokenisation
@dataclass
class Token:
    content: str
    type: str = "argument"           # Token constructor default
    has_value: bool = False


def tokenize(command: str, args=()) -> list:
    """Port of Modifier.CommandTokenise followed by its token-typing pass."""
    cmd = command.strip(JS_TRIM)     # GetInputCommand trims the input (JavaScript semantics)
    tokens, tc = [], []
    in_quote = None
    seen_vc = False
    n = len(cmd)
    for i in range(n):
        if not tc:
            seen_vc = False
        ch = cmd[i]
        nxt = cmd[i + 1] if i + 1 < n else None
        if in_quote is None and (ch == SEPARATION_CHAR or
                                 (not seen_vc and nxt not in ("\\", "/") and ch in VALUE_CHARS)):
            if ch != SEPARATION_CHAR:
                tc.append(ch)
            if tc:
                d = _arg_details(args, "".join(tc))
                tokens.append(Token("".join(tc), has_value=bool(d and d.value_count > 0)))
            tc = []
        else:
            if in_quote is not None and ch == in_quote:
                in_quote = None
            elif in_quote is None and ch in QUOTE_CHARS:
                in_quote = ch
            tc.append(ch)
            a = _arg_details(args, "".join(tc))
            if len(tc) == 2 and tc[0] == "-" and a is not None:
                tokens.append(Token("".join(tc), has_value=a.value_count > 0))
                tc = []
                if a.value_count == 0 and i + 1 < n and cmd[i + 1] != SEPARATION_CHAR:
                    tc.append(tokens[-1].content[0])
        seen_vc = seen_vc or ch in VALUE_CHARS
    if tc:
        d = _arg_details(args, "".join(tc))
        tokens.append(Token("".join(tc), has_value=bool(d and d.value_count > 0)))
    if not tokens:
        return tokens
    tokens[0].type = "command"
    _assign_types(tokens)
    return tokens


_NOT_LT = "[^" + LINE_TERMINATORS + "]"
_STRIP = re.compile(r"(['\"])(" + _NOT_LT + r"*?)\1")
_WINPATH1 = re.compile(r"\A(?:\\\\[^\\]+|[a-zA-Z]:|\.[\\/])((?:\\[^\\]+)+\\)?([^<>:]*)\Z")
_WINPATH2 = re.compile(r"\A[^<>:]+\.[a-zA-Z0-9]{2,4}\Z")
_LINPATH1 = re.compile(r"\A/[a-zA-Z0-9\-_ .]+/[a-zA-Z0-9\-_/ .]+\Z")
_LINPATH2 = re.compile(r"\A~/")
_REGISTRY = re.compile(r"\A(HKLM|HKCC|HKCR|HKCU|HKU|HKEY_(LOCAL_MACHINE|CURRENT_CONFIG|CLASSES_ROOT|"
                       r"CURRENT_USER|USERS))\\?", re.IGNORECASE | re.ASCII)
_IPV4ISH = re.compile(r"[12]?[0-9]?[0-9]\.[12]?[0-9]?[0-9]\.[12]?[0-9]?[0-9]\.[12]?[0-9]?[0-9]")
_WMIC = re.compile(r"wmic(\.exe)?", re.IGNORECASE | re.ASCII)


def _assign_types(tokens):
    """Port of the typing loop at the end of CommandTokenise (JS regex semantics: ``\\d`` is
    [0-9], ``.`` excludes line terminators, ``$`` is end of input, /i is ASCII-only)."""
    for i, x in enumerate(tokens[1:]):
        prev = tokens[i]
        t = _STRIP.sub(r"\2", x.content)
        if (prev.content[-1:] in VALUE_CHARS and prev.content) or not t.startswith(tuple(COMMON_OPTION_CHARS)):
            x.type = "value"
            if (_WMIC.search(tokens[0].content)
                    and not any(tok.type == "disabled" for tok in tokens[1:2 + i])
                    and not (prev.type == "argument" and prev.content[-1:] in VALUE_CHARS
                             and prev.content)):
                x.type = "disabled"
        if _WINPATH1.match(t) or _WINPATH2.match(t):
            x.type = "path"
        if _LINPATH1.match(t) or _LINPATH2.match(t) or t == "/tmp":
            x.type = "path"
        if t == "-":
            x.type = "path"
        if _REGISTRY.match(t):
            x.type = "disabled"
        if t.startswith("http:") or t.startswith("https:") or _IPV4ISH.search(t):
            x.type = "url"


def collapse_separators(command: str) -> str:
    """The trimmed command with every run of separators outside quotes replaced by one
    separator (quote state tracked exactly as the tokeniser does)."""
    cmd = command.strip(JS_TRIM)
    out = []
    quote = None
    prev_sep = False
    for ch in cmd:
        if quote is None and ch == SEPARATION_CHAR:
            if not prev_sep:
                out.append(ch)
            prev_sep = True
            continue
        prev_sep = False
        if quote is not None and ch == quote:
            quote = None
        elif quote is None and ch in QUOTE_CHARS:
            quote = ch
        out.append(ch)
    return "".join(out)


def faithful(command: str, tokens) -> bool:
    """True if the generator, changing nothing, spells the command as the command itself up to
    collapsing runs of separators. Tokenisation that re-spells a command -- splitting a known
    two-character option off a longer word (``-command`` -> ``-c ommand``), or dropping the
    separator after a token that ends with a value character (``/user: bob`` -> ``/user:bob``)
    -- yields outputs the generator produces but that are not execution-equivalent; such
    commands are outside the exact domain."""
    if not tokens:
        return False
    return assemble(tokens, [t.content for t in tokens]) == collapse_separators(command)


def assemble(tokens, contents) -> str:
    """UpdateUITokens: spans joined by a space, except after a token whose ORIGINAL content
    ends in a value character."""
    out = []
    for i, (tok, c) in enumerate(zip(tokens, contents)):
        out.append(c)
        if i < len(tokens) - 1 and tok.content[-1:] not in VALUE_CHARS:
            out.append(" ")
    return "".join(out)


# -------------------------------------------------------------------------- modifiers as SFTs
_LEAD = CharSet.of(COMMON_OPTION_CHARS)
_VC = CharSet.of(VALUE_CHARS)
_ACCEPT_Q = CharSet([(ord("a"), ord("z")), (ord("A"), ord("Z")), (ord("0"), ord("9")),
                     (ord("-"), ord("-")), (ord("/"), ord("/"))])   # /^[a-z0-9\-\/]$/i
_QUOTE = CharSet.of('"')
_SPACE = CharSet.of(" ")


def sft_character_insertion(chars: CharSet, offset: int, forced: bool = False) -> SFT:
    """CharacterInsertion.GenerateOutput on one token of an included type.

    The characters at indices ``Offset .. lastChar-1`` are *eligible*: after each, zero or more
    characters of ``chars`` may be added (the do/while loop; its continuation probability is
    always positive, so any count is possible). ``lastChar`` is the token length minus one when the
    token starts with an option character and ends with a value character, so the final character
    is then not eligible. With ``forced`` (Probability 1: ``Math.random() > 0`` holds with
    probability 1) at least one character is added after every eligible character.

    Tokens of length at most ``Offset`` that start with an option character and end with a value
    character trigger a generator artefact (the last character is emitted twice); see
    :func:`insertion_artefact`. This transducer leaves such tokens unchanged; callers exclude them.
    """
    T = SFT()
    init = T.new()
    T.start = {init}
    T.final.add(init)
    k = max(0, int(offset))
    P = {}            # P[(j, lead)]: the first j < = k characters copied, no insertion possible
    A, B = {}, {}     # A[(lead, vc)]: copied a char at index >= k (vc: it is a value char);
    for lead in (0, 1):                      # B[(lead, vc)]: added >= 1 character after it
        for vc in (0, 1):
            A[(lead, vc)] = T.new()
            B[(lead, vc)] = T.new()
            last_ineligible = bool(lead and vc)   # if this char is the last, it was not eligible
            if not forced or last_ineligible:
                T.final.add(A[(lead, vc)])
            if not last_ineligible:
                T.final.add(B[(lead, vc)])
        for j in range(1, k + 1):
            P[(j, lead)] = T.new()
            T.final.add(P[(j, lead)])

    def split(lead_fixed=None):
        out = []
        for lead in (0, 1):
            if lead_fixed is not None and lead != lead_fixed:
                continue
            base = ANY if lead_fixed is not None else (_LEAD if lead else cs_minus(ANY, _LEAD))
            for vc in (0, 1):
                g = sfa.cs_and(base, _VC) if vc else cs_minus(base, _VC)
                out.append((g, lead, vc))
        return out
    for g, lead, vc in split():                       # index 0
        T.add(init, g, ("copy",), A[(lead, vc)] if k == 0 else P[(1, lead)])
    for lead in (0, 1):
        for j in range(1, k + 1):
            for g, _, vc in split(lead):
                T.add(P[(j, lead)], g, ("copy",), P[(j + 1, lead)] if j < k else A[(lead, vc)])
        for vc in (0, 1):
            T.add(A[(lead, vc)], None, ("set", chars), B[(lead, vc)])
            T.add(B[(lead, vc)], None, ("set", chars), B[(lead, vc)])
            for g, _, vc2 in split(lead):
                T.add(B[(lead, vc)], g, ("copy",), A[(lead, vc2)])
                if not forced:
                    T.add(A[(lead, vc)], g, ("copy",), A[(lead, vc2)])
    return T


def insertion_artefact(content: str, offset: int) -> bool:
    """True if CharacterInsertion would corrupt this token: it starts with an option character,
    ends with a value character and is no longer than Offset, so ``slice(0, Offset)`` already
    holds the whole token and ``slice(lastChar)`` appends its last character a second time. This
    happens for every token, whatever its type, whenever the modifier is enabled."""
    k = max(0, int(offset))
    return (len(content) > 0 and content[0] in COMMON_OPTION_CHARS
            and content[-1] in VALUE_CHARS and len(content) <= k)


def sft_quote_insertion() -> SFT:
    """QuoteInsertion.AddQuotes on each space-separated part of the token: after a character in
    [a-z0-9-/] (case-insensitive) whose successor is in that class or is the end of the part, a
    '"' may be added. If an odd number were added, the LAST '"' of the part's result (inserted or
    original) is removed."""
    T = SFT()
    Q, X = {}, {}
    for p in (0, 1):
        for r in (0, 1):
            for need in (0, 1):
                Q[(p, r, need)] = T.new()
            X[(p, r)] = T.new()

    def ok(p, r):
        return (p == 0 and not r) or (p == 1 and r)
    for (p, r, need), s in Q.items():
        if ok(p, r):
            T.final.add(s)
    for (p, r), s in X.items():
        if ok(p, r):
            T.final.add(s)
    T.start = {Q[(0, 0, 0)]}
    other = cs_minus(ANY, cs_or(_ACCEPT_Q, _QUOTE, _SPACE))
    for (p, r, need), s in Q.items():
        if ok(p, r):                                     # end of part on a space
            T.add(s, _SPACE, ("copy",), Q[(0, 0, 0)])
        if not need and not r:                           # an original '"': keep or remove it
            T.add(s, _QUOTE, ("copy",), Q[(p, r, 0)])
            T.add(s, _QUOTE, ("str", ""), Q[(p, 1, 0)])
        T.add(s, _ACCEPT_Q, ("copy",), X[(p, r)])
        if not need:
            T.add(s, other, ("copy",), Q[(p, r, 0)])
    for (p, r), s in X.items():
        T.add(s, None, ("str", ""), Q[(p, r, 0)])        # no quote after this character
        if not r:
            T.add(s, None, ("str", '"'), Q[(1 - p, r, 1)])   # add a quote
            T.add(s, None, ("str", ""), Q[(1 - p, 1, 1)])    # add one that the parity fix removes
    return T


def sft_option_char_substitution(chars: str) -> SFT:
    """OptionCharSubstitution: if the first character is in OutputOptionChars and the second is
    not (or there is none), it may be replaced by another character of the set."""
    O = CharSet.of(chars)
    T = SFT()
    init, rest, chk = T.new(), T.new(), T.new()
    T.start = {init}
    T.final |= {init, rest, chk}
    T.add(init, cs_minus(ANY, O), ("copy",), rest)
    T.add(init, O, ("copy",), rest)
    T.add(init, O, ("set", O), chk)
    T.add(chk, cs_minus(ANY, O), ("copy",), rest)
    T.copy_loop(rest)
    return T


def sft_random_case() -> SFT:
    """RandomCase: each character independently kept or flipped (JS toLowerCase/toUpperCase)."""
    T = SFT()
    s = T.new()
    T.start = T.final = {s}
    T.add(s, ANY, ("copy",), s)
    T.add(s, ANY, ("flip",), s)
    return T


# -------------------------------------------------------------------------- FilePathTransformer
# src/Modifiers/FilePathTransformer.ts. Three rewrites of a token, in this order, each a
# JavaScript String.replace with a global regular expression and a callback: every match is
# found left to right on the input of that rewrite (non-overlapping, leftmost) and replaced
# independently.
PATH_KEYWORDS = ("debug", "system32", "compile", "winsxs", "temp", "update")
PATH_KEYWORDS_NIX = ("/usr/bin", "/usr/sbin", "/etc", "/var", "/var/log", "/var/lib", "/tmp",
                     "/usr/libexec", "/usr/share", "/usr/local")
_SLASH = CharSet.of("\\/")
_NOSLASH = cs_minus(ANY, _SLASH)


def _flag(v) -> bool:
    """A checkbox argument as the constructor receives it (absent: undefined, falsy)."""
    return v is True or (isinstance(v, str) and v.strip().lower() == "true")


def _sft_window(replacements, forced: bool) -> SFT:
    """``replace(/([^\\/])([\\/])([^\\/])/g, ...)``: each match ``a b c`` becomes ``a + X +
    c`` for ``X`` in ``replacements(b)`` (an SFT fragment builder), or stays (unless forced).
    The leftmost-match scan is a guess-and-verify automaton: a non-slash is a match start iff
    a slash and a non-slash follow it."""
    T = SFT()
    scan, nm, nms = T.new(), T.new(), T.new()   # nm: after a non-slash that started no match
    T.start = {scan}                             # nms: ... followed by a slash
    T.final = {scan, nm, nms}
    for st in (scan, nm):
        T.add(st, _SLASH, ("copy",), scan if st == scan else nms)
        T.add(st, _NOSLASH, ("copy",), nm)       # not a match start (verified by nm / nms)
        for b in "\\/":
            a_ = T.new()
            T.add(st, _NOSLASH, ("copy",), a_)    # a: a match starts here
            c_ = T.new()
            if not forced:
                T.add(a_, CharSet.of(b), ("copy",), c_)
            replacements(T, a_, b, c_)            # reads b, emits X, ends in c_
            T.add(c_, _NOSLASH, ("copy",), scan)  # c; the scan resumes after it
    T.add(nms, _SLASH, ("copy",), scan)          # a non-slash here would have made a match
    return T


def sft_path_traversal(forced: bool = False) -> SFT:
    """PathTraversal without ValidFilePaths: after the slash ``b`` of a match, one or more of
    ``kw b .. b`` (kw in the keywords) or ``. b``."""
    def rep(T, a_, b, c_):
        mid, loop = T.new(), T.new()
        T.add(a_, CharSet.of(b), ("str", b), mid)
        for o in [k + b + ".." + b for k in PATH_KEYWORDS] + ["." + b]:
            T.add(mid, None, ("str", o), loop)              # do { ... } while (...): >= 1
            T.add(loop, None, ("str", o), loop)
        T.add(loop, None, ("str", ""), c_)
    return _sft_window(rep, forced)


def sft_path_prefix() -> SFT:
    """PathTraversal with ValidFilePaths: a token starting with '/' always gets a prefix from
    KeywordsNix followed by '/..' once per '/' of the prefix."""
    T = SFT()
    s0, rest = T.new(), T.new()
    T.start = {s0}
    T.final = {s0, rest}
    for pre in PATH_KEYWORDS_NIX:
        T.add(s0, CharSet.of("/"), ("str", pre + "/.." * pre.count("/") + "/"), rest)
    T.add(s0, cs_minus(ANY, CharSet.of("/")), ("copy",), rest)
    T.copy_loop(rest)
    return T


def sft_substitute_slashes(forced: bool = False) -> SFT:
    """``replace(/(?<!:)(?:[/]+|[\\]+)/g, (a, i) => CoinFlip(p) && i > 0 ? other * len : a)``:
    maximal runs of one kind of slash, not preceded by ':' (a run after ':' is matched from its
    second character), each swapped to the other kind unless it starts the token."""
    T = SFT()
    p0, pc, po = T.new(), T.new(), T.new()       # at index 0 / after ':' / after anything else
    T.start = {p0}
    run = {}
    for k in "\\/":
        for swap in (0, 1):
            run[(k, swap)] = T.new()
    T.final = {p0, pc, po} | set(run.values())
    other = {"\\": "/", "/": "\\"}

    def at_scan(src, first):
        T.add(src, CharSet.of(":"), ("copy",), pc)
        T.add(src, cs_minus(ANY, CharSet.of(":\\/")), ("copy",), po)
        for k in "\\/":
            if src == pc:
                T.add(src, CharSet.of(k), ("copy",), po)          # no match at this index
                continue
            if first or not forced:
                T.add(src, CharSet.of(k), ("copy",), run[(k, 0)])
            if not first:
                T.add(src, CharSet.of(k), ("str", other[k]), run[(k, 1)])
    at_scan(p0, True)
    at_scan(pc, False)
    at_scan(po, False)
    for (k, swap), st in run.items():
        T.add(st, CharSet.of(k), ("str", other[k]) if swap else ("copy",), st)
        # the run ends; the next character is scanned with a slash before it
        T.add(st, cs_minus(ANY, CharSet.of("\\/:")), ("copy",), po)
        T.add(st, CharSet.of(":"), ("copy",), pc)
        k2 = other[k]
        if not forced:
            T.add(st, CharSet.of(k2), ("copy",), run[(k2, 0)])
        T.add(st, CharSet.of(k2), ("str", other[k2]), run[(k2, 1)])
    return T


def sft_extra_slashes(forced: bool = False) -> SFT:
    """ExtraSlashes: with CoinFlip(p) for the token, each match's slash ``b`` becomes ``b``
    repeated at least twice (or stays). Without forcing, staying is also the token-level
    outcome, so the token-level coin adds nothing."""
    def rep(T, a_, b, c_):
        mid = T.new()
        T.add(a_, CharSet.of(b), ("str", b + b), mid)
        T.add(mid, None, ("str", b), mid)
        T.add(mid, None, ("str", ""), c_)
    return _sft_window(rep, forced)


# ------------------------------------------------------------------------------------- Sed
# src/Types/Sed.ts: SedStatement.FORMAT (JavaScript '$' without the m flag is the end of input).
SED_FORMAT = re.compile(r"\As/((?:[^/\\]|\\(?:\\|/))+?)/((?:[^/\\]|\\(?:\\|/))*?)/([ig])?\Z")
_SED_UNESCAPE = re.compile(r"\\(\\|/)")
_ASTRAL = CharSet([(0x10000, 0x10FFFF)])
_NOT_ASTRAL = CharSet([(0, 0xFFFF)])


@dataclass(frozen=True)
class SedStatement:
    find: str
    replace: tuple
    ci: bool


def sed_statements(text) -> list:
    """The statements the Sed modifier compiles, in order. Empty lines are skipped; a line that
    does not match FORMAT makes the constructor throw, which the modifier catches and logs: the
    line is skipped."""
    if not text:
        raise OutOfDomain("Sed without statements (the modifier throws)")
    out = []
    for x in str(text).split("\n"):
        if not x:
            continue
        m = SED_FORMAT.match(x)
        if not m:
            continue
        find = _SED_UNESCAPE.sub(r"\1", m[1])
        rep = tuple(_SED_UNESCAPE.sub(r"\1", m[2]).split("|"))
        out.append(SedStatement(find, rep, m[3] is not None and "i" in m[3]))
    return out


def len16(s: str) -> int:
    return sum(2 if ord(c) > 0xFFFF else 1 for c in s)


def js_upper(c: str) -> str:
    """String.prototype.toUpperCase of one BMP code unit (astral characters: unchanged; none of
    them occurs in a statement or, but for Sed's own replacements, in a token)."""
    return sfa.js_tables()["upper"].get(ord(c), c)


_UPPER_INV = None
_EXPANDING = None


def _upper_tables():
    global _UPPER_INV, _EXPANDING
    if _UPPER_INV is None:
        inv, exp = {}, []
        for k, v in sfa.js_tables()["upper"].items():
            inv.setdefault(v, []).append(k)
            if len16(v) != 1:
                exp.append(k)
        _UPPER_INV = inv
        _EXPANDING = CharSet([(k, k) for k in sorted(exp)])
    return _UPPER_INV, _EXPANDING


def ci_class(f: str) -> CharSet:
    """{c : toUpperCase(c) == toUpperCase(f)} for one character f."""
    inv, _ = _upper_tables()
    u = js_upper(f)
    cps = set(inv.get(u, []))
    if len(u) == 1 and ord(u) not in sfa.js_tables()["upper"]:
        cps.add(ord(u))                      # u upper-cases to itself
    return CharSet([(k, k) for k in sorted(cps)])


def expanding() -> CharSet:
    """Characters whose upper case is not one UTF-16 code unit long (``ß`` -> ``SS``)."""
    return _upper_tables()[1]


def _contains_unit(u: str) -> CharSet:
    """Characters whose upper case contains the code unit ``u``."""
    cps = [k for k, v in sfa.js_tables()["upper"].items() if u in v]
    if ord(u) not in sfa.js_tables()["upper"]:
        cps.append(ord(u))
    return CharSet([(k, k) for k in sorted(set(cps))])


def sed_match_bounds(st: SedStatement):
    """(sufficient, necessary): regular languages with sufficient <= {contents on which
    StringIndex finds the statement} <= necessary. Exact for case-sensitive statements and for
    one-character case-insensitive ones."""
    if not st.ci:
        L = sfa.concat(sfa.any_string(), sfa.literal(st.find), sfa.any_string())
        return L, L
    uf = js_upper(st.find[0]) if len(st.find) == 1 else None
    if uf is not None and len(uf) == 1:
        L = sfa.concat(sfa.any_string(), sfa.charset_lang(_contains_unit(uf)), sfa.any_string())
        return L, L
    suff = sfa.concat(sfa.any_string(), sfa.seq([ci_class(c) for c in st.find]), sfa.any_string())
    u0 = "".join(js_upper(c) for c in st.find)[0]
    nec = sfa.concat(sfa.any_string(), sfa.charset_lang(_contains_unit(u0)), sfa.any_string())
    return suff, nec


def sft_sed_over(st: SedStatement) -> SFT:
    """A sound over-approximation of one statement: any set of disjoint occurrences of ``find``
    (each character matched case-insensitively if the statement is) replaced by any of its
    replacements. Every well-formed run of the generator is one of these."""
    T = SFT()
    q = T.new()
    T.start, T.final = {q}, {q}
    T.add(q, ANY, ("copy",), q)
    guards = [ci_class(ch) if st.ci else CharSet.of(ch) for ch in st.find]
    for r in sorted(set(st.replace)):
        prev = q
        for j, g in enumerate(guards):
            nxt = q if j == len(guards) - 1 else T.new()
            T.add(prev, g, ("str", r if j == 0 else ""), nxt)
            prev = nxt
    return T


def sft_sed_letters(stmts) -> SFT:
    """The composition, in order, of :func:`sft_sed_over` for one-character statements whose
    replacements are single characters: a one-state relation mapping each character to itself
    or to any character the statements reachable after it can turn it into."""
    guards = [ci_class(st.find) if st.ci else CharSet.of(st.find) for st in stmts]
    parts = sfa.minterms(guards + [ANY])
    T = SFT()
    q = T.new()
    T.start, T.final = {q}, {q}
    T.add(q, ANY, ("copy",), q)
    for part in parts:
        rep = chr(part.iv[0][0])
        reach = set()                       # outcomes other than the character itself
        for st, g in zip(stmts, guards):
            new = set()
            if rep in g:
                new |= set(st.replace)
            for x in reach:
                if x in g:
                    new |= set(st.replace)
            reach |= new
        if reach:
            T.add(q, part, ("set", CharSet.of("".join(sorted(reach)))), q)
    return T


def _sed_over_stages(stmts):
    """Over-approximation of the statements in order, consecutive one-character statements
    with one-character replacements merged into one stage."""
    out, run = [], []
    for st in stmts:
        if len(st.find) == 1 and all(len(r) == 1 for r in st.replace):
            run.append(st)
            continue
        if run:
            out.append(sft_sed_letters(run))
            run = []
        out.append(sft_sed_over(st))
    if run:
        out.append(sft_sed_letters(run))
    return out


def sft_sed(st: SedStatement, forced: bool = False) -> SFT:
    """One Sed statement on one token (Sed.GenerateOutput), exact on its well-formed runs when
    ``find`` is one BMP character; :func:`sft_sed_over` otherwise.

    The first occurrence is searched case-insensitively if the statement is (StringIndex), the
    later ones case-sensitively (indexOf). At each occurrence ``i`` a replacement ``r`` is
    chosen; with probability ``p`` it replaces the occurrence; the next search starts at
    ``i + len(r) + 1`` (UTF-16 units) of the updated content: after a replacement one original
    character is skipped, otherwise ``len(r)`` units are. ``forced`` (p >= 1): every occurrence
    found is replaced. Before the first case-insensitive match, a character whose upper case is
    longer shifts the index the generator uses (see the module docstring); the well-formed runs
    from there on are over-approximated (state Z)."""
    f = st.find
    if len(f) != 1 or ord(f) > 0xFFFF or (st.ci and len16(js_upper(f)) != 1):
        return sft_sed_over(st)
    T = SFT()
    S0, S1 = T.new(), T.new()
    T.start = {S0}
    m0 = ci_class(f) if st.ci else CharSet.of(f)
    m1 = CharSet.of(f)
    reps = sorted(set(st.replace))
    width = max([1] + [len16(r) for r in reps])
    K = {0: S1}
    for n in range(1, width + 1):
        K[n] = T.new()
    for n in range(1, width + 1):
        T.add(K[n], _NOT_ASTRAL, ("copy",), K[n - 1])
        T.add(K[n], _ASTRAL, ("copy",), K[max(0, n - 2)])

    def occurrence(s, guard):
        for r in reps:
            T.add(s, guard, ("str", r), K[1])
            if not forced:
                T.add(s, guard, ("copy",), K[len16(r)])
    occurrence(S0, m0)
    occurrence(S1, m1)
    T.add(S1, cs_minus(ANY, m1), ("copy",), S1)
    if st.ci:
        shift = cs_minus(expanding(), m0)
        T.add(S0, cs_minus(ANY, cs_or(m0, shift)), ("copy",), S0)
        Z = T.new()
        T.add(S0, shift, ("copy",), Z)
        T.add(Z, ANY, ("copy",), Z)
        for r in reps:
            T.add(Z, m0, ("str", r), Z)
    else:
        T.add(S0, cs_minus(ANY, m0), ("copy",), S0)
    T.final = set(range(len(T)))
    return T


# -------------------------------------------------------------------------- models and closures
@dataclass
class ToolProfile:
    """One ArgFuscator profile (a model may hold several OS/version variants)."""
    tool: str
    index: int
    modifiers: list                     # [(name, params)] in the model's (= application) order
    args: list = field(default_factory=list)
    platform: str = ""

    @property
    def name(self) -> str:
        return f"argfuscator:{self.tool}#{self.index}"

    def ordered(self) -> list:
        """The enabled modifiers in the order the generator applies them."""
        return sorted(self.modifiers, key=lambda nm: CANONICAL_ORDER.index(nm[0])
                      if nm[0] in CANONICAL_ORDER else len(CANONICAL_ORDER))

    def _uses(self, name, p) -> bool:
        return name in MODELLED and name in ENABLED and _probability(p) > 0 and _supported(name, p)

    def modelled(self) -> list:
        return [n for n, p in self.ordered() if self._uses(n, p)]

    def skipped(self) -> list:
        return [n for n, p in self.ordered() if not self._uses(n, p) and _probability(p) > 0]

    def sed_statements(self) -> list:
        """The compiled statements behind the Sed entries of :meth:`transducers`, in order."""
        for name, p in self.ordered():
            if name == "Sed" and name in ENABLED and _probability(p) > 0:
                return sed_statements(p.get("SedStatements"))
        return []

    def _token_stages(self, trs, tok, L0, filter_sed=True):
        """The stages applied to a token: (name, T, active) in order. A Sed statement is inactive
        when it cannot match at the start of the modifier on any content the token can have
        then: the generator skips it, and the model leaves the content unchanged (it would
        otherwise over-approximate it)."""
        out, sts, k = [], self.sed_statements(), 0
        L = L0
        pre = None
        for name, applies, T in trs:
            st = None
            if name == "Sed" and filter_sed:
                st, k = sts[k], k + 1
            if tok.type not in applies:
                continue
            if name == "Sed" and filter_sed:
                if pre is None:
                    pre = sfa.reduce(L)
                _, nec = sed_match_bounds(st)
                if sfa.intersect(pre, nec).is_empty():
                    out.append((name, T, False))
                    continue
            else:
                L = sfa.image(L, T)
            out.append((name, T, True))
        return out

    def transducers(self, over: bool = False):
        """[(name, applies_to, SFT)] for the modelled modifiers, in application order (Sed: one
        entry per compiled statement). ``over``: Sed statements by their one-state
        over-approximation, consecutive one-character ones merged (for whole-language
        analyses, whose counterexamples are re-checked exactly); the entries then no longer
        correspond to statements."""
        key = (over, frozenset(ENABLED))
        cache = self.__dict__.setdefault("_transducers", {})
        if key not in cache:
            cache[key] = self._build_transducers(over)
        return list(cache[key])

    def _build_transducers(self, over: bool):
        from . import argfuscator_mods as mods
        for name, p in self.ordered():
            # a skipped modifier must be able to change nothing; with Probability 1 only
            # OptionCharSubstitution can (it may pick the same character)
            if not self._uses(name, p) and _probability(p) >= 1 and name != "OptionCharSubstitution":
                raise OutOfDomain(f"{name} with Probability 1 is not enabled in this analysis")
        out = []
        for name, p in self.ordered():
            if not self._uses(name, p):
                continue
            applies = set(p.get("AppliesTo", []))
            forced = _probability(p) >= 1
            if name == "CharacterInsertion":
                cs = CharSet.of("".join(p.get("Characters", [])))   # split('') -> code units
                out.append((name, applies, sft_character_insertion(cs, _offset(p), forced)))
            elif name == "QuoteInsertion":
                if forced:
                    raise OutOfDomain("QuoteInsertion with Probability 1 is not modelled")
                out.append((name, applies, sft_quote_insertion()))
            elif name == "OptionCharSubstitution":
                # Probability 1 still allows the same character: the filter compares a primitive
                # with a String object (x !== NewTokenContent[0] is always true).
                out.append((name, applies, sft_option_char_substitution("".join(p["OutputOptionChars"]))))
            elif name == "RandomCase":
                if forced:
                    raise OutOfDomain("RandomCase with Probability 1 is not modelled")
                out.append((name, applies, sft_random_case()))
            elif name == "FilePathTransformer":
                # one stage per enabled rewrite, in the generator's order
                if _flag(p.get("PathTraversal")):
                    out.append((name, applies, sft_path_prefix() if _flag(p.get("ValidFilePaths"))
                                else sft_path_traversal(forced)))
                if _flag(p.get("SubstituteSlashes")):
                    out.append((name, applies, sft_substitute_slashes(forced)))
                if _flag(p.get("ExtraSlashes")):
                    out.append((name, applies, sft_extra_slashes(forced)))
            elif name == "Sed":
                sts = sed_statements(p.get("SedStatements"))
                for T in (_sed_over_stages(sts) if over else [sft_sed(st, forced) for st in sts]):
                    out.append((name, applies, T))
            elif name == "Regex":
                out.append((name, applies, mods.sft_regex(p, forced)))
            elif name == "ReorderArgs":
                out.append((name, set(ALL_TYPES), mods.sft_swap_long_short(self.args, forced)))
            elif name == "Shorthands":
                if not self.args:
                    raise OutOfDomain("Shorthands without known arguments (the GUI refuses it)")
                out.append((name, applies, mods.sft_shorthands(self.args, p, forced)))
            elif name == "UrlTransformer":
                build = {"PathTraversal": mods.sft_url_traversal,
                         "LeaveOutDoubleSlashes": mods.sft_leave_out_double_slashes,
                         "SubstituteSlashes": mods.sft_url_substitute_slashes,
                         "IpToHex": mods.sft_ip_to_hex}
                for step in mods.url_steps(p):
                    out.append((name, applies, build[step](forced)))
        return out

    def check_domain(self, command: str, tokens=None):
        """Raise OutOfDomain if the command is outside the domain on which closure() is exact."""
        if any(0xD800 <= ord(ch) <= 0xDFFF or ord(ch) > 0xFFFF for ch in command):
            raise OutOfDomain("command contains characters outside the BMP or surrogate code units")
        toks = tokens if tokens is not None else tokenize(command, self.args)
        if not faithful(command, toks):
            raise OutOfDomain("the generator's tokenisation re-spells the command (a known option "
                              "split inside a word, or a separator dropped after a value "
                              "character); its outputs are not validated equivalents")
        for name, p in self.ordered():
            if name in ("CharacterInsertion",) and _probability(p) > 0:
                if any(ord(ch) > 0xFFFF for ch in "".join(p.get("Characters", []))):
                    raise OutOfDomain("CharacterInsertion characters outside the BMP")
                toks = tokens if tokens is not None else tokenize(command, self.args)
                if any(insertion_artefact(t.content, _offset(p)) for t in toks):
                    raise OutOfDomain("CharacterInsertion would duplicate a token's value character "
                                      "(generator artefact)")

    def token_closures(self, command: str, over: bool = False, max_states: Optional[int] = None,
                       fallback: bool = False):
        """(tokens, [SNFA per token], exact) -- each token's set of reachable contents.

        When a token's exact language exceeds ``max_states`` states after a Sed statement,
        raises ClosureTooLarge, or with ``fallback`` over-approximates that token's remaining
        active statements (:func:`_sed_over_stages`; a superset, ``exact`` False)."""
        tokens = tokenize(command, self.args)
        self.check_domain(command, tokens)
        trs = self.transducers(over)
        sts = [] if over else self.sed_statements()
        langs, exact = [], True
        for tok in tokens:
            L = sfa.literal(tok.content)
            stages = self._token_stages(trs, tok, L, filter_sed=not over)
            # statement behind each exact Sed stage (the stages list every statement in order)
            stmt = iter(sts)
            rest = None
            for name, T, active in stages:
                st = next(stmt) if name == "Sed" and not over else None
                if rest is not None:
                    if active and name == "Sed":
                        rest.append(st)
                    continue
                if not active:
                    continue
                if getattr(T, "inexact", False) and not sfa.intersect(L, T.trigger).is_empty():
                    exact = False              # IpToHex: a superset; members are confirmed
                L = sfa.image(L, T)
                if name == "Sed":
                    L = sfa.reduce(L)
                    if max_states is not None and len(L) > max_states:
                        if not fallback:
                            raise ClosureTooLarge(f"token {tok.content!r}: more than {max_states} states")
                        rest, exact = [], False
            if rest:
                for T in _sed_over_stages(rest):
                    L = sfa.reduce(sfa.image(L, T))
            langs.append(L)
        return tokens, langs, exact

    def closure(self, command: str, over: bool = False, max_states: Optional[int] = None) -> SNFA:
        """tau(command): the command itself, or any output the generator can assemble from it
        using the modelled modifiers (``over``: with Sed's over-approximation, as in the
        whole-language model). Raises ClosureInexact when the exact closure is not regular in
        the form built here (IpToHex on a token that can contain a dotted quad); use
        :meth:`closure_sound` there."""
        tokens, langs, exact = self.token_closures(command, over, max_states)
        if not exact and not over:
            raise ClosureInexact("IpToHex applies: only a superset is built (closure_sound)")
        return self._assemble(command, tokens, langs)

    @staticmethod
    def _assemble(command, tokens, langs) -> SNFA:
        parts = []
        for i, (tok, L) in enumerate(zip(tokens, langs)):
            parts.append(L)
            if i < len(tokens) - 1 and tok.content[-1:] not in VALUE_CHARS:
                parts.append(sfa.literal(" "))
        return sfa.union(sfa.literal(command), sfa.concat(*parts)) if parts else sfa.literal(command)

    def closure_sound(self, command: str, max_states: int = None):
        """(language, exact): the exact closure if every token fits the budget; otherwise a
        superset in which the Sed statements a token reaches after exceeding the budget are
        over-approximated (exact = False). Inclusions in the superset prove robustness; a word
        of the superset is a generator output iff :meth:`generates`."""
        tokens, langs, exact = self.token_closures(command, max_states=max_states or CLOSURE_MAX_STATES,
                                                   fallback=True)
        return self._assemble(command, tokens, langs), exact

    def generates(self, command: str, x: str) -> bool:
        """Exact membership of x in tau(command), without building the closure."""
        return self.explain(command, x) is not None

    def escapes(self, command: str, M: SNFA, max_refinements: int = 25):
        """Is tau(command) included in M? (True, None), (False, x) with x a generator output
        outside M, or (None, reason). Uses the exact closure when it fits the budget, else the
        over-approximation with every counterexample confirmed exactly and refuted ones added
        to M."""
        L, exact = self.closure_sound(command)
        for _ in range(max_refinements):
            ok, x = sfa.included(L, M)
            if ok is not False:
                return ok, (None if ok else x)
            if exact or self.generates(command, x):
                return False, x
            M = sfa.union(M, sfa.literal(x))
        return None, f"{max_refinements} spurious counterexamples of the Sed over-approximation"

    def explain(self, command: str, x: str):
        """A generation trace for ``x`` in ``closure(command)``, or None if ``x`` is not in it.

        Returns ``{"identity": True}`` when ``x == command``, else
        ``{"tokens": [{"content", "type", "steps": [[modifier, before, after], ...],
        "output"}, ...]}`` where each step is one modelled modifier applied to one token. The
        trace is replayed by the independent checker against a transliteration of the
        generator, without using any automaton."""
        if x == command:
            return {"identity": True}
        tokens = tokenize(command, self.args)
        self.check_domain(command, tokens)
        trs = self.transducers()
        # candidate token pieces from the over-approximating languages (supersets, small);
        # each piece is then decided exactly backwards from the piece (sfa.word_chain)
        _, over_langs, _ = self.token_closures(command, over=True)
        chains = []
        for tok in tokens:
            stages = self._token_stages(trs, tok, sfa.literal(tok.content))
            Ts = [(n_, T) for n_, T, active in stages if active]
            chains.append((tok, Ts, [(n_, a) for n_, _, a in stages]))
        n = len(x)
        memo, exact = {}, {}

        def ends(i, p):
            key = (i, p)
            if key not in memo:
                L = sfa.remove_eps(over_langs[i])
                S = L.eclose(L.start)
                out = [p] if S & L.final else []
                q = p
                while q < n and S:
                    S = L.step(S, x[q])
                    q += 1
                    if S & L.final:
                        out.append(q)
                memo[key] = out
            return memo[key]

        def chain_of(i, p, q):
            key = (i, p, q)
            if key not in exact:
                tok, Ts, _ = chains[i]
                exact[key] = sfa.word_chain(tok.content, [T for _, T in Ts], x[p:q],
                                            prefer_identity=lambda k: Ts[k][0] == "Sed")
            return exact[key]
        seen = set()

        def split(i, p):
            if (i, p) in seen:
                return None
            seen.add((i, p))
            for q in ends(i, p):
                if i == len(tokens) - 1:
                    if q == n and chain_of(i, p, q) is not None:
                        return [(p, q)]
                    continue
                r = q
                if tokens[i].content[-1:] not in VALUE_CHARS:
                    if q < n and x[q] == " ":
                        r = q + 1
                    else:
                        continue
                if chain_of(i, p, q) is None:
                    continue
                rest = split(i + 1, r)
                if rest is not None:
                    return [(p, q)] + rest
            return None
        spans = split(0, 0) if tokens else None
        if spans is None:
            return None
        out = []
        for i, ((tok, Ts, stages), (p, q)) in enumerate(zip(chains, spans)):
            chain = chain_of(i, p, q)
            steps, k = [], 0
            for name, active in stages:       # an inactive Sed statement leaves the content
                if active:
                    steps.append([name, chain[k], chain[k + 1]])
                    k += 1
                else:
                    steps.append([name, chain[k], chain[k]])
            out.append({"content": tok.content, "type": tok.type, "steps": steps, "output": x[p:q]})
        return {"tokens": out}

    # interface used by ruleproof.robustness
    @property
    def classes(self):
        return [_Assume(self)]

    def closure_nfa(self, command: str):
        return sfa.to_rp_nfa(self.closure(command))

    def closure_nfa_sound(self, command: str):
        L, exact = self.closure_sound(command)
        return sfa.to_rp_nfa(L), exact

    def replay_model(self) -> dict:
        """The model as the independent replay reads it."""
        return {"modifiers": [[n, p] for n, p in self.modifiers],
                "arguments": [[list(a.aliases), a.value_count, a.redundant] for a in self.args],
                "enabled": sorted(ENABLED)}

    def to_spec(self) -> dict:
        return {"name": self.name, "tool": self.tool, "profile": self.index,
                **self.replay_model(),
                "semantics": "argfuscator-exact-v2"}

    @staticmethod
    def from_spec(spec: dict) -> "ToolProfile":
        return ToolProfile(spec["tool"], spec["profile"], [tuple(m) for m in spec["modifiers"]],
                           [Arg(tuple(a[0]), a[1], a[2]) for a in spec.get("arguments", [])])


@dataclass(frozen=True)
class _Assume:
    profile: ToolProfile

    @property
    def assumption(self) -> str:
        return (f"the outputs ArgFuscator's generator can produce for {self.profile.tool} under its "
                f"published, binary-validated model ({', '.join(self.profile.modelled())}) execute "
                f"as the original command")


def load_models(models_dir: str, platform: Optional[str] = "windows") -> dict:
    """{tool basename (lower, without .json): [ToolProfile, ...]}"""
    out = {}
    for fn in sorted(os.listdir(models_dir)):
        if not fn.endswith(".json"):
            continue
        with open(os.path.join(models_dir, fn), encoding="utf-8") as fh:
            m = json.load(fh)
        tool = fn[:-5].lower()
        for idx, prof in enumerate(m.get("profiles", [])):
            if platform and prof.get("platform") != platform:
                continue
            params = prof.get("parameters", {})
            mods = list(params.get("modifiers", {}).items())
            out.setdefault(tool, []).append(ToolProfile(
                tool, idx, mods, arguments_roundtrip(params.get("arguments")), prof.get("platform", "")))
    return out


def declared_command(profile_json: dict) -> tuple:
    """(command string, [(text, declared type)]) of a model's sample command, assembled as
    ApplyTemplate does (no space after an 'argument' entry ending in a value character)."""
    entries = [list(e.items())[0] for e in profile_json["parameters"]["command"]]
    out = []
    for i, (typ, text) in enumerate(entries):
        if i > 0:
            ptyp, ptext = entries[i - 1]
            if not (ptyp == "argument" and ptext != "" and ptext[-1] in VALUE_CHARS):
                out.append(SEPARATION_CHAR)
        out.append(text)
    return "".join(out), entries
