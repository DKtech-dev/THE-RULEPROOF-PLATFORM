"""Model v5 (registry V5, elevation item X2): v4 plus a sound over-approximation that closes the
residual defect R-v4-1 (L32).

**The defect.** ArgFuscator's Sed (src/Modifiers/Sed.ts, Types/Sed.ts) finds a statement's
*first* match with ``Content.toUpperCase().indexOf(Find.toUpperCase())`` (case-insensitive
statements) and edits ``Content`` at that index. After a character whose upper case is longer
than one code unit (ŉ, U+0149 -> "ʼN"), upper-case indices exceed the original's, so the edit
lands to the right of the true match. Later matches of the same statement use the
case-sensitive ``Content.indexOf(Find, ...)`` and are aligned. In D4 the *input* has no such
character, but Sed's own replacements (makecab, adfind, extrac32, expand p1) and
CharacterInsertion before Sed (expand p1) can put one into the token.

**Over-approximation.** Let pos be the position of the first expanding character e in the
token when Sed runs.
- Every match whose upper-case index is below pos is aligned and lies before e, so the real run
  and the model's aligned run agree on the token strictly before e.
- A real first match at upper-case index pos (it matches upper(e)'s first code unit; for
  ẚ -> "Aʾ" a Find 'a' does) edits at original index pos, i.e. e itself. A real first match
  beyond pos edits strictly after e.
- A match cannot start strictly before pos and extend over e. In the real run it would need
  upper(e)'s first code unit at an index >= 1 of upper(Find). In the model it would need a Find
  character that matches e. ``check_assumptions`` asserts both are impossible. It also asserts
  that no Find character matches e in the model at all, so the model never edits e and keeps it
  at pos.
- So every real output equals a model output's prefix strictly before its first expanding
  character, followed by something.

The stage SHIFT copies the token up to the first expanding character (exclusive), then replaces
the rest of the token, that character included, by any content. It runs right after Sed. On the profiles concerned no modifier follows Sed in the UI's
order (Shorthands and UrlTransformer are the only ones after Sed; ``check_assumptions`` asserts
their absence). SHIFT is applied to every profile on which Sed is used and some modifier
parameter contains an expanding character; that is a superset of the profiles where the defect
can occur. Elsewhere v5 is v4.
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "src"))

import model_v4 as m4  # noqa: E402
from ruleproof import sfa, argfuscator as af, argfuscator_global as ag  # noqa: E402
from ruleproof.sfa import SFT, cs_minus  # noqa: E402

EXP = m4.EXPANDING
AFTER_SED = ("Shorthands", "UrlTransformer")


def _exp_chars(s: str) -> set:
    return {c for c in s if c in EXP}


def shifty(profile) -> bool:
    """Sed is used and some parameter of a used modifier contains an expanding character."""
    used = profile.modelled()
    if "Sed" not in used:
        return False
    return any(_exp_chars(json.dumps(p, ensure_ascii=False)) for n, p in profile.ordered() if n in used)


def check_assumptions(profile):
    """The conditions of the soundness argument (module docstring); AssertionError if one fails."""
    used = profile.modelled()
    order = [n for n, _ in profile.ordered() if n in used]
    assert not any(n in order[order.index("Sed") + 1:] for n in AFTER_SED), "a modifier follows Sed"
    trig = set()
    for n, p in profile.ordered():
        if n in used:
            trig |= _exp_chars(json.dumps(p, ensure_ascii=False))
    for st in profile.sed_statements():
        fu = "".join(af.js_upper(c) for c in st.find)
        for e in trig:
            ue = "".join(af.js_upper(c) for c in e)
            assert ue[0] not in fu[1:], f"Find {st.find!r} can match across the expansion of {e!r}"
            assert e not in st.find and all(af.js_upper(c) != ue for c in st.find), \
                f"Find {st.find!r} can match {e!r} itself"


def shift_sft() -> SFT:
    T = SFT()
    c, f = T.new(), T.new()
    T.start = {c}
    T.final = {c, f}
    T.add(c, cs_minus(ag.CONTENT, EXP), ("copy",), c)
    T.add(c, EXP, ("str", ""), f)                 # the first expanding character and everything
    T.add(f, ag.CONTENT, ("str", ""), f)          # after it are deleted ...
    T.add(f, None, ("set", ag.CONTENT), f)        # ... and any content is written instead
    return T


SHIFT = shift_sft()


SHARP_S_CAPITAL = "\u1e9e"   # ẞ: its lower case ß has an expanding upper case (amendment A2)


def in_domain5(command: str) -> bool:
    """D4' = D4 minus ẞ (V5 amendment A2)."""
    return m4.in_domain4(command) and SHARP_S_CAPITAL not in command


def _sed_applies(profile):
    for n, p in profile.ordered():
        if n == "Sed":
            return set(p.get("AppliesTo", []))
    return set()


class GlobalModelV5(m4.GlobalModelV4):
    _CACHE = {}

    def __init__(self, profile, tool=None):
        super().__init__(profile, tool)
        if shifty(profile):
            check_assumptions(profile)
            last = max(i for i, (n, _) in enumerate(self.stages) if n == "Sed")
            self.stages.insert(last + 1, ("SedShift", ag.dispatch(SHIFT, _sed_applies(profile))))


def closure5(profile, command: str, max_states=None):
    """(language, exact): the v5 per-command semantics. v4's, with SHIFT applied after Sed to the
    tokens Sed applies to, on shifty profiles."""
    if not in_domain5(command):
        raise af.OutOfDomain("v5: the command is outside D4' (multi-character upper case, or U+1E9E)")
    if not shifty(profile):
        return m4.closure4(profile, command, max_states)
    check_assumptions(profile)
    tokens, langs, exact = profile.token_closures(command, max_states=max_states or af.CLOSURE_MAX_STATES,
                                                  fallback=True)
    app = _sed_applies(profile)
    langs = [sfa.reduce(sfa.image(L, SHIFT)) if t.type in app else L for t, L in zip(tokens, langs)]
    ends_vc = sfa.concat(sfa.any_string(ag.CONTENT), sfa.union(*[sfa.literal(c) for c in ag.VC]))
    parts = []
    for i, L in enumerate(langs):
        if i < len(langs) - 1:
            a = sfa.intersect(L, ends_vc)
            b = sfa.concat(sfa.difference(L, ends_vc), sfa.literal(" "))
            parts.append(sfa.union(a, b))
        else:
            parts.append(L)
    lang = sfa.union(sfa.literal(command), sfa.concat(*parts)) if parts else sfa.literal(command)
    return lang, exact


_GEN_CACHE: dict = {}


def generates5(profile, command: str, x: str) -> bool:
    """x in the v5 per-command semantics of command. The language is memoised per (profile,
    command, enabled modifiers, modifier order): closure5 is a pure function of these, and the
    E12 checks ask for hundreds of outputs of the same command (performance only)."""
    key = (id(profile), command, frozenset(af.ENABLED), af.ToolProfile.ordered)
    hit = _GEN_CACHE.get(key)
    if hit is None or hit[0] is not profile:
        if len(_GEN_CACHE) > 64:
            _GEN_CACHE.clear()
        hit = _GEN_CACHE[key] = (profile, closure5(profile, command)[0])
    return bool(hit[1].accepts(x))
