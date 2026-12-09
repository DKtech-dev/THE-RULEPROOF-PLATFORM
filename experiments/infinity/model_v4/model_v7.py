"""Model v7 (registry F-ORD, e12v6 causes C1 and C2): v6 with CharacterInsertion made sound when
other modifiers run before it, as they do in the profile-file order.

**C1.** ``CharacterInsertion.ts`` protects ``slice(0, Offset)`` of the token's ``Char[]``. Sed
sets content with ``split("")``, so after Sed has written a supplementary-plane character the
array holds UTF-16 code units and Offset counts code units. The model counts code points, so
real insertions can start up to one character per such character earlier than v6 allows.
**Fix:** if an earlier enabled modifier's parameters contain a supplementary-plane character, the
insertion stage uses Offset 0. Its image contains the image for every Offset >= 0, so it is a
sound over-approximation. (An insertion between two halves of a surrogate pair would need
Offset to end inside a pair; such outputs contain lone surrogates and lie outside the
model's alphabet. None occurred in e12v6.)

**C2.** A token that starts with an option character, ends with a value character and is no
longer than Offset makes ``CharacterInsertion.ts`` append its last character a second time
(``insertion_artefact``). The frozen model excludes inputs that contain such tokens, but an
earlier modifier (Shorthands: ``-ixfrver=`` -> ``-i=``) can create one. **Fix:** if any enabled
modifier precedes the insertion stage and Offset > 0, the stage's transducer is the union of the
v6 transducer and an artefact transducer that maps every such token to itself followed by its
last character; tokens of the types the modifier does not edit get identity ∪ artefact, because
``slice(0, Offset)`` and ``slice(lastChar)`` run on every token. The artefact output is deterministic, so the union contains the real output.

Everything else is v6. Frozen code is not edited: ``ToolProfile._build_transducers`` is wrapped.
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "src"))

import model_v6 as m6  # noqa: E402
import model_v5 as m5  # noqa: E402
from ruleproof import argfuscator as af, sfa  # noqa: E402
from ruleproof.sfa import SFT, CharSet  # noqa: E402

_ORIG_BUILD = af.ToolProfile._build_transducers
_ENABLED = False


def _has_astral(params) -> bool:
    return any(ord(c) > 0xFFFF for c in json.dumps(params, ensure_ascii=False))


def artefact_sft(offset: int) -> SFT:
    """t -> t + t[-1] for tokens t with t[0] an option character, t[-1] a value character and
    len(t) <= offset (code points; a superset of the tokens with len16(t) <= offset)."""
    T = SFT()
    s0 = T.new()
    T.start = {s0}
    fin = T.new()
    T.final = {fin}
    opt = CharSet.of(af.COMMON_OPTION_CHARS)
    # after the option character, j more characters have been copied (token length j + 1)
    mids = [T.new() for _ in range(max(0, offset - 1))]
    if offset >= 1 and mids:
        T.add(s0, opt, ("copy",), mids[0])
    for j, m in enumerate(mids):          # token length so far: j + 1
        for v in af.VALUE_CHARS:          # the final value character, emitted twice
            if j + 2 <= offset:
                T.add(m, CharSet.of(v), ("str", v + v), fin)
        if j + 1 < len(mids):
            T.add(m, sfa.ANY, ("copy",), mids[j + 1])
    return T


def sft_union(a: SFT, b: SFT) -> SFT:
    T = SFT()
    for src in (a, b):
        base = len(T.trans)
        for _ in src.trans:
            T.new()
        for s, ts in enumerate(src.trans):
            for g, out, t in ts:
                T.trans[base + s].append((g, out, base + t))
        T.start |= {base + s for s in src.start}
        T.final |= {base + s for s in src.final}
    return T


def _build_v7(self, over: bool):
    out = _ORIG_BUILD(self, over)
    params = dict(self.ordered())
    used = [n for n, p in self.ordered() if self._uses(n, p)]
    res = []
    for name, applies, T in out:
        if name == "CharacterInsertion":
            p = params[name]
            before = used[:used.index(name)]
            k = af._offset(p)
            astral = any(_has_astral(params[n]) for n in before)
            if astral and k > 0:                                   # C1
                cs = CharSet.of("".join(p.get("Characters", [])))
                T = af.sft_character_insertion(cs, 0, af._probability(p) >= 1)
            if before and k > 0:                                   # C2
                T = sft_union(T, artefact_sft(k))
                res.append((name, applies, T))
                # slice(0, Offset) and slice(lastChar) run on every token, whatever its type
                rest = set(af.ALL_TYPES) - set(applies)
                if rest:
                    res.append(("CharacterInsertionArtefact", rest,
                                sft_union(SFT.identity(), artefact_sft(k))))
                continue
        res.append((name, applies, T))
    return res


def affected(profile) -> bool:
    """True if v7's transducers differ from v6's on this profile."""
    used = [n for n, p in profile.ordered() if profile._uses(n, p)]
    if "CharacterInsertion" not in used:
        return False
    p = dict(profile.ordered())["CharacterInsertion"]
    return af._offset(p) > 0 and used.index("CharacterInsertion") > 0


def enable():
    global _ENABLED
    m6.enable()
    af.ToolProfile._build_transducers = _build_v7
    _ENABLED = True


GlobalModelV7 = m5.GlobalModelV5
closure7 = m5.closure5
generates7 = m5.generates5
