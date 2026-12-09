"""Command-line obfuscation models as regular closures over strings.

RuleProof's core asks questions about a rule over *every* event in a declared reference
semantics, treating a field value such as ``CommandLine`` as an opaque string. A real
adversary does not supply arbitrary strings: to evade a process-creation rule they rewrite
the command line of the *invoked program* into a surface form that the program still executes
identically but that defeats the rule's substring and wildcard matching (MITRE ATT&CK
T1027.010, command-line obfuscation). This module models such a rewrite as a transformation

    tau : command  ->  { execution-equivalent surface forms of that command }

so that the robustness question

    "is there a command the rule matches whose tau-image contains a form the rule misses?"

becomes an automata emptiness / witness-search question that RuleProof's existing product
engine decides exactly (see :mod:`ruleproof.product`).

Scope and soundness
-------------------
Each class below is a *regular* closure: ``tau(c)`` is a regular language, built here as a
Thompson NFA over :class:`ruleproof.charset.CharSet`. Regularity is what makes the closure,
which is infinite, decidable against a rule's regular match language in one emptiness check
rather than by sampling.

The *execution-equivalence* of the forms in ``tau(c)`` is an **assumption**, declared per
class with its provenance. RuleProof cannot execute Windows binaries, so it does not and must
not claim to have verified that a form runs identically. The assumption is grounded in public,
independently produced evidence:

* the metacharacter and quoting behaviour documented for the Windows command interpreter and
  ``CommandLineToArgvW`` (Microsoft documentation);
* the per-executable, binary-validated susceptibility models published by ArgFuscator
  (Beukema, https://argfuscator.net/, model format 2.0), which record, for a named executable,
  which character-level transformations leave its parsed arguments unchanged;
* the attack/evasion pairs released with AMIDES (Uetz et al., USENIX Security 2024,
  Distinguished Artifact), each validated by its authors to execute the same action.

Only transformations that survive into the *invoked program's own* command line -- the string
a process-creation sensor (e.g. Sysmon event ID 1) records for that process -- are modelled,
because that is the string the rule is evaluated against. Shell-layer tricks whose effect is
normalised away before the child process is logged are deliberately excluded.

Direction of soundness (stated precisely, and relied on by :mod:`ruleproof.robustness`):

* A **robustness** verdict (``tau(c)`` is entirely inside the rule's match set) is proved by an
  emptiness result. If the implemented ``tau`` *over-approximates* the real attacker's closure
  ``tau_real`` (``tau_real(c) subset-of tau(c)``), a robustness proof for ``tau`` implies
  robustness for ``tau_real``. Over-approximation therefore keeps robustness **sound** and only
  risks being conservative (reporting a rule evadable when the real attacker cannot).
* An **evasion witness** is a single string ``w`` in ``tau(c)`` that the rule misses. For a
  witness to be a genuine evasion it must be a genuine member of the declared class. The
  constructors below are written to emit only members of the class they name, and the caller
  confirms the rule misses ``w`` with the independent matcher; the remaining obligation -- that
  ``w`` executes as ``c`` -- rests on the declared equivalence assumption and is reported as
  such, never asserted as verified.

Every class records ``assumption`` (the equivalence it relies on) and ``provenance`` (the
public source) so a certificate and a reviewer can see exactly what is being trusted.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from .charset import CharSet
from .regex import build_nfa, NFA

# --------------------------------------------------------------------------------------------
# Token typing
# --------------------------------------------------------------------------------------------
# ArgFuscator applies a transformation only to tokens of certain kinds (command, argument,
# value, url, path). We type the tokens of a concrete command line with a conservative
# tokenizer: whitespace-separated, the first token is the command (image/basename), a token
# beginning with an option lead character ('-', '/', or a unicode dash) is an argument, and
# everything else is a value. This typing decides where a class may act; it never changes the
# characters of c, only which spans a modifier is allowed to touch.

_OPTION_LEADS = "-/–—―−"  # hyphen, en/em/horizontal-bar dashes, minus sign


@dataclass(frozen=True)
class Token:
    text: str
    start: int          # index into the command string
    kind: str           # 'command' | 'argument' | 'value'


def tokenize(command: str) -> list:
    """Split *command* into typed tokens over its literal characters.

    Spans between tokens (runs of spaces) are not returned; the obfuscation constructors
    reinsert the original separators verbatim, so the surface form differs from *command*
    only inside the tokens a class is allowed to touch.
    """
    toks = []
    i, n = 0, len(command)
    first = True
    while i < n:
        if command[i] == " ":
            i += 1
            continue
        j = i
        while j < n and command[j] != " ":
            j += 1
        word = command[i:j]
        if first:
            kind = "command"
            first = False
        elif word[:1] in _OPTION_LEADS:
            kind = "argument"
        else:
            kind = "value"
        toks.append(Token(word, i, kind))
        i = j
    return toks


# --------------------------------------------------------------------------------------------
# Regular-closure building blocks (AST tuples consumed by ruleproof.regex.build_nfa)
# --------------------------------------------------------------------------------------------
def _lit(ch: str):
    return ("set", CharSet.of(ch))


def _lit_ci(ch: str):
    cs = CharSet.of(ch)
    return ("set", cs.casefold_closure())


def _opt(node):
    """Zero or one occurrence of *node*."""
    return ("rep", node, 0, 1)


def _star(node):
    return ("rep", node, 0, None)


def _cat(nodes):
    return ("cat", list(nodes))


# --------------------------------------------------------------------------------------------
# Obfuscation classes
# --------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ObfClass:
    """One command-line obfuscation technique as a regular closure.

    ``build(command, tokens)`` returns an AST (for :func:`ruleproof.regex.build_nfa`) whose
    language is ``tau(command)``: the set of surface forms this technique can produce from
    ``command``. ``command`` is always a member (every class includes the identity, so the
    original always survives the closure, which is what lets robustness mean "every form,
    including unobfuscated, matches").
    """
    name: str
    assumption: str
    provenance: str
    kinds: frozenset            # token kinds this class may act on
    build: Callable
    params: tuple = ()          # (key, value) pairs that reconstruct this class; see to_spec


def _per_char_builder(name, assumption, provenance, kinds, between, within):
    """Construct an ObfClass that rewrites each applicable token character by character.

    ``within(ch)`` returns an AST for the surface forms of a single character ``ch`` (at
    least ``ch`` itself). ``between()`` returns an AST inserted *between* consecutive
    characters of an applicable token (e.g. optional ignored characters), or ``None``.
    Characters outside applicable tokens, and all separators, are emitted verbatim.
    """
    kinds = frozenset(kinds)

    def build(command: str, tokens):
        spans = {t.start: t for t in tokens if t.kind in kinds}
        nodes = []
        i, n = 0, len(command)
        while i < n:
            tok = spans.get(i)
            if tok is not None:
                for k, ch in enumerate(tok.text):
                    if k and between is not None:
                        nodes.append(between())
                    nodes.append(within(ch))
                i += len(tok.text)
            else:
                nodes.append(_lit(command[i]))
                i += 1
        return _cat(nodes)

    return ObfClass(name, assumption, provenance, kinds, build)


# -- character insertion: characters the target tool ignores, placed inside its tokens --------
# ArgFuscator's CharacterInsertion modifier inserts, between argument/value characters, code
# points that the parsed executable discards. We use a compact, conservative representative set
# of such "ignored" code points; the full per-executable set lives in the imported profile. A
# single inserted character already breaks a literal substring match, which is all a witness
# needs; the closure allows runs of them.
_IGNORED_REPRESENTATIVES = CharSet([
    (0x200B, 0x200F),   # zero-width space/joiners, LRM/RLM
    (0x202A, 0x202E),   # bidi embedding/override
    (0x2060, 0x2064),   # word joiner, invisible operators
    (0xFEFF, 0xFEFF),   # zero-width no-break space / BOM
])


def char_insertion(ignored: Optional[CharSet] = None) -> ObfClass:
    ins = ignored if ignored is not None else _IGNORED_REPRESENTATIVES
    cls = _per_char_builder(
        "char_insertion",
        "the invoked program discards the inserted code points while parsing its arguments, "
        "so the executed action is unchanged; the inserted code points remain in the command "
        "line recorded for the process.",
        "ArgFuscator CharacterInsertion modifier (per-executable, binary-validated); "
        "Beukema, Windows command-line obfuscation.",
        kinds={"argument", "value"},
        between=lambda: _star(("set", ins)),
        within=lambda ch: _lit(ch),
    )
    return _with_params(cls, (("ignored_intervals", tuple(ins.iv)),))


def _with_params(cls: ObfClass, params):
    return ObfClass(cls.name, cls.assumption, cls.provenance, cls.kinds, cls.build, tuple(params))


# -- quote insertion: quotation marks the argument parser strips ------------------------------
# CommandLineToArgvW and cmd.exe remove quotation marks that do not enclose whitespace, so
# cert""util and "certutil" parse to certutil. The quotes remain in the recorded command line.
def quote_insertion() -> ObfClass:
    q = _lit('"')
    return _per_char_builder(
        "quote_insertion",
        "paired quotation marks that enclose no separator are removed by the argument parser "
        "(CommandLineToArgvW / cmd.exe), leaving the parsed tokens unchanged; the quotation "
        "marks remain in the recorded command line.",
        "Microsoft CommandLineToArgvW parsing rules; ArgFuscator QuoteInsertion modifier; "
        "AMIDES win_susp_schtask_creation evasion (/\"create\").",
        kinds={"argument", "value"},
        between=lambda: _opt(q),
        within=lambda ch: _lit(ch),
    )


# -- random case: case-insensitive parsing ----------------------------------------------------
# The Windows filesystem resolves the image name case-insensitively, and many argument parsers
# (PowerShell cmdlets/parameters, numerous native tools) compare case-insensitively. A rule's
# `contains`/wildcard atom is already case-insensitive in RuleProof's reference semantics, so
# this class only produces an evasion against a *case-sensitive* atom (e.g. `|cased`); over the
# default case-insensitive semantics tau(c) is inside the atom and the class proves robustness.
def random_case(kinds=("command", "argument", "value")) -> ObfClass:
    return _per_char_builder(
        "random_case",
        "the invoked program resolves the affected token case-insensitively, so changing the "
        "case of its letters does not change the executed action.",
        "Windows case-insensitive path resolution; ArgFuscator RandomCase modifier.",
        kinds=set(kinds),
        between=None,
        within=_lit_ci,
    )


# -- option-character substitution: interchangeable option lead characters --------------------
# Many native Windows tools accept '/' and '-' (and some unicode dash look-alikes) interchangeably
# as the option lead. We substitute only the leading character of argument tokens.
def option_char_substitution(leads: str = "-/–—−") -> ObfClass:
    lead_set = CharSet.of(leads)

    def build(command: str, tokens):
        spans = {t.start: t for t in tokens if t.kind == "argument"}
        nodes = []
        i, n = 0, len(command)
        while i < n:
            tok = spans.get(i)
            if tok is not None and tok.text[:1] in leads:
                nodes.append(("set", lead_set))
                for ch in tok.text[1:]:
                    nodes.append(_lit(ch))
                i += len(tok.text)
            else:
                nodes.append(_lit(command[i]))
                i += 1
        return _cat(nodes)

    return ObfClass(
        "option_char_substitution",
        "the invoked program accepts the substituted option lead character as equivalent, so "
        "the parsed options are unchanged.",
        "ArgFuscator OptionCharSubstitution modifier (per-executable, binary-validated).",
        frozenset({"argument"}),
        build,
        (("leads", leads),),
    )


# -- executable-extension drop: foo.exe launched as foo ---------------------------------------
# Windows appends a default .exe when resolving a bare image name, so `cscript` runs
# `cscript.exe`. We make a trailing, case-insensitive `.exe` on the command token optional.
def exe_drop() -> ObfClass:
    def build(command: str, tokens):
        if not tokens or tokens[0].kind != "command":
            return _cat([_lit(c) for c in command])
        cmd0 = tokens[0].text
        nodes = []
        # command token, with optional trailing .exe (case-insensitive)
        base = cmd0
        tail = None
        low = cmd0.lower()
        if low.endswith(".exe"):
            base, tail = cmd0[:-4], cmd0[-4:]
        for ch in base:
            nodes.append(_lit(ch))
        if tail is not None:
            nodes.append(_opt(_cat([_lit_ci(ch) for ch in tail])))
        for ch in command[len(cmd0):]:
            nodes.append(_lit(ch))
        return _cat(nodes)

    return ObfClass(
        "exe_drop",
        "Windows resolves a bare image name by appending the default .exe extension, so the "
        "action is unchanged whether or not .exe is written.",
        "Windows image-path resolution; AMIDES win_mal_adwind evasion (cscript vs cscript.exe).",
        frozenset({"command"}),
        build,
    )


# --------------------------------------------------------------------------------------------
# Profiles
# --------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Profile:
    """A named bundle of obfuscation classes applied together (their closures composed)."""
    name: str
    classes: tuple

    def to_spec(self) -> dict:
        """A JSON-serialisable description that reconstructs this profile (for certificates)."""
        return {"name": self.name,
                "classes": [{"name": c.name, "params": {k: v for k, v in c.params}}
                            for c in self.classes]}

    @staticmethod
    def from_spec(spec: dict) -> "Profile":
        classes = []
        for c in spec["classes"]:
            name, params = c["name"], c.get("params", {})
            if name == "char_insertion":
                iv = params.get("ignored_intervals")
                cs = CharSet([tuple(x) for x in iv]) if iv else None
                classes.append(char_insertion(cs))
            elif name == "quote_insertion":
                classes.append(quote_insertion())
            elif name == "random_case":
                classes.append(random_case())
            elif name == "option_char_substitution":
                classes.append(option_char_substitution(params.get("leads", "-/–—−")))
            elif name == "exe_drop":
                classes.append(exe_drop())
            else:
                raise ValueError(f"unknown obfuscation class {name!r}")
        return Profile(spec["name"], tuple(classes))

    def closure_nfa(self, command: str) -> NFA:
        """NFA for tau(command): all classes in this profile applied together.

        Classes compose by sharing the same per-character scaffold: we build one AST where each
        applicable token character may take any of the single-character surface forms allowed by
        any class acting on its token kind, with any between-character insertions allowed by any
        such class. This is exactly the union of the classes' independent per-character effects,
        which is the set of forms reachable by applying the techniques together.
        """
        return build_nfa(_composed_ast(command, self.classes))


def _composed_ast(command: str, classes):
    tokens = tokenize(command)
    starts = {t.start: t for t in tokens}
    # Gather, per token kind, the acting classes' character/between effects.
    def within_forms(ch, kind):
        alts = [_lit(ch)]
        for c in classes:
            if kind in c.kinds and c.name == "random_case":
                alts.append(_lit_ci(ch))
        # dedupe trivially identical alternatives
        return alts[0] if len(alts) == 1 else ("alt", alts)

    def _ignored_of(c):
        iv = dict(c.params).get("ignored_intervals")
        return CharSet([tuple(x) for x in iv]) if iv else _IGNORED_REPRESENTATIVES

    def between_nodes(kind):
        outs = []
        for c in classes:
            if kind in c.kinds and c.name == "char_insertion":
                outs.append(_star(("set", _ignored_of(c))))
            if kind in c.kinds and c.name == "quote_insertion":
                outs.append(_opt(_lit('"')))
        return outs

    has_optsub = any(c.name == "option_char_substitution" for c in classes)
    has_exedrop = any(c.name == "exe_drop" for c in classes)
    _optcls = next((c for c in classes if c.name == "option_char_substitution"), None)
    opt_leads = CharSet.of(dict(_optcls.params).get("leads", "-/–—−")) if _optcls \
        else CharSet.of("-/–—−")

    nodes = []
    i, n = 0, len(command)
    while i < n:
        tok = starts.get(i)
        if tok is None:
            nodes.append(_lit(command[i]))
            i += 1
            continue
        text = tok.text
        # option lead substitution on the first character of an argument token
        lead_sub = has_optsub and tok.kind == "argument" and text[:1] in "-/–—−"
        # optional .exe on a command token
        exe_tail = None
        body = text
        if has_exedrop and tok.kind == "command" and text.lower().endswith(".exe"):
            body, exe_tail = text[:-4], text[-4:]
        for k, ch in enumerate(body):
            if k:
                nodes.extend(between_nodes(tok.kind))
            if k == 0 and lead_sub:
                nodes.append(("set", opt_leads))
            else:
                nodes.append(within_forms(ch, tok.kind))
        if exe_tail is not None:
            nodes.append(_opt(_cat([_lit_ci(c) for c in exe_tail])))
        i += len(text)
    return _cat(nodes)


# Built-in classes keyed by name.
BUILTIN = {
    "char_insertion": char_insertion,
    "quote_insertion": quote_insertion,
    "random_case": random_case,
    "option_char_substitution": option_char_substitution,
    "exe_drop": exe_drop,
}


def profile(name: str, class_names) -> Profile:
    return Profile(name, tuple(BUILTIN[c]() for c in class_names))
