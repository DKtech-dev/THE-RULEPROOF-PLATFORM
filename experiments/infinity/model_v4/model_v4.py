"""Model v4: corrections to the v3 attacker model found by E12 (the real generator as oracle).

The frozen v3 modules are not edited (their code fingerprints identify the running and finished
experiments). v4 wraps them:

1. **Renderer spacing (E12 class b).** ArgFuscator's UI prints a space after a token unless the
   token's *final* content ends in a value character ('=' or ':'). v3 fixed the separator at
   tokenisation, from the *original* content (CLOSE_SP / CLOSE_NONE markers;
   ``ToolProfile._assemble``). v4 inserts a respacing stage before the erasing stage of the
   whole-language chain, and assembles the per-command closure from the final contents.
2. **Domain D4 (E12 class a, and L25).** Commands that contain a character whose JavaScript upper
   case is longer than one code unit (``argfuscator.expanding()``, 102 characters such as U+00DF
   and U+FB06) are outside the domain. On them Sed's case-insensitive search computes its index
   in the upper-cased string, which is misaligned with the original, and RandomCase writes
   multi-character flips, which Windows does not treat as case variants (E9 run 2). Verdicts are
   stated for D4 = D minus those commands.

Everything else is v3.
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "src"))

from ruleproof import sfa, argfuscator as af, argfuscator_global as ag  # noqa: E402
from ruleproof.sfa import SFT, cs_minus  # noqa: E402

EXPANDING = af.expanding()
DOMAIN4_CHARS = cs_minus(ag.BMP, EXPANDING)
_VCS = ag._cs("".join(ag.VC))
_CONTENT_NOT_VC = cs_minus(ag.CONTENT, _VCS)


def respace_sft() -> SFT:
    """Rewrites every CLOSE_SP / CLOSE_NONE marker from the token's final last character:
    CLOSE_NONE if it is a value character, otherwise CLOSE_SP (an empty token: CLOSE_SP, as
    ``''.length ? ... : ''`` is not a value character). CLOSE_LAST and everything else is copied."""
    T = SFT()
    n, v = T.new(), T.new()            # last content character of the current token: not VC / VC
    T.start = {n}
    T.final = {n, v}
    for q in (n, v):
        T.add(q, _CONTENT_NOT_VC, ("copy",), n)
        T.add(q, _VCS, ("copy",), v)
        T.add(q, ag.OPENS, ("copy",), n)
        T.add(q, ag._cs(ag.CLOSE_LAST), ("copy",), n)
        T.add(q, ag._cs(ag.CLOSE_SP + ag.CLOSE_NONE), ("str", ag.CLOSE_NONE if q == v else ag.CLOSE_SP), n)
    return T


class GlobalModelV4(ag.GlobalModel):
    _CACHE = {}

    def __init__(self, profile, tool=None):
        super().__init__(profile, tool)
        self.respace = respace_sft()

    def marked(self, L):
        return super().marked(sfa.intersect(L, sfa.any_string(DOMAIN4_CHARS)))

    def chain(self, L, multi_flip="over"):
        langs = [self.marked(L)]
        for _, D in self.stages:
            img = sfa.image(langs[-1], D, multi_flip=multi_flip)
            if len(img) > ag.REDUCE_ABOVE:
                img = sfa.reduce(img, rounds=1)
            langs.append(img)
        langs.append(sfa.image(langs[-1], self.respace))
        langs.append(sfa.image(langs[-1], self.erase))
        return langs

    def preimage(self, L, langs, x):
        ts = [D for _, D in self.stages] + [self.respace, self.erase]
        ch = sfa.chain_preimage(langs, ts, x)
        if ch is None:
            return None
        return sfa.preimage_witness(sfa.intersect(L, sfa.any_string(DOMAIN4_CHARS)), self.tok, ch[0])


def in_domain4(command: str) -> bool:
    return not any(c in EXPANDING for c in command)


def closure4(profile, command: str, max_states=None):
    """(language, exact): tau_p(command) under v4 per-command semantics. Raises OutOfDomain
    outside D4 or outside v3's domain."""
    if not in_domain4(command):
        raise af.OutOfDomain("v4: the command contains a character with a multi-character upper case")
    tokens, langs, exact = profile.token_closures(command, max_states=max_states or af.CLOSURE_MAX_STATES,
                                                  fallback=True)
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


def generates4(profile, command: str, x: str) -> bool:
    lang, _ = closure4(profile, command)
    return bool(lang.accepts(x))
