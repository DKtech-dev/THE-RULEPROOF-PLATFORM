"""Regression (RULEPROOF INFINITY, R2-3): the "over" approximation of multi-character case
flips in ``sfa.image`` must contain the exact image. It did not: the gadget's first edge was
labelled with the source characters, so ``ß`` -> ``SS`` (and ``ﬅ`` -> ``ST``, ...) were missing
from the image, and OMEGA's closed-literal shortcut and whole-language images were unsound for
them. Found by the INFINITY certificate experiment E1 with the exact re-check."""
from ruleproof import argfuscator as af
from ruleproof import sfa
from ruleproof.charset import CharSet
from ruleproof.sfa import js_tables


def _multi_sources():
    return sorted((chr(k) if isinstance(k, int) else k)
                  for k, v in js_tables()["flip"].items() if len(v) > 1)


def test_over_contains_exact_for_every_multi_flip_character():
    srcs = _multi_sources()
    assert srcs
    T = af.sft_random_case()
    for ch in srcs:
        for w in (ch, "a" + ch + "b"):
            e = sfa.image(sfa.literal(w), T, multi_flip="exact")
            o = sfa.image(sfa.literal(w), T, multi_flip="over")
            ok, x = sfa.included(e, o)
            assert ok is True, (hex(ord(ch)), x)


def test_over_on_a_language():
    T = af.sft_random_case()
    L = sfa.concat(sfa.literal(" "), sfa.charset_lang(CharSet.of(chr(0xDF) + chr(0xFB05))),
                   sfa.literal("op"))
    ok, _ = sfa.included(sfa.image(L, T, multi_flip="exact"), sfa.image(L, T, multi_flip="over"))
    assert ok is True
