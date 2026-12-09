"""Inverse images of symbolic transducers, backward membership chains, and the bounded
closure: exact while it fits its budget, otherwise a superset whose words are confirmed by
exact membership."""
import importlib.util
import os
import random

import pytest

from ruleproof import argfuscator as af, sfa
from ruleproof.charset import CharSet

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "af_replay_pre", os.path.join(HERE, "..", "independent", "argfuscator-replay", "replay.py"))
replay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(replay)

TRANSDUCERS = {
    "sed": lambda: af.sft_sed(af.SedStatement("a", ("ａ", "bc", ""), True)),
    "sed_forced": lambda: af.sft_sed(af.SedStatement("s", ("ˢ",), True), True),
    "sed_over": lambda: af.sft_sed_over(af.SedStatement("ab", ("x",), True)),
    "sed_letters": lambda: af.sft_sed_letters(af.sed_statements("s/a/ᵃ/i\ns/b/ᵇ|a/i")),
    "case": af.sft_random_case,
    "insertion": lambda: af.sft_character_insertion(CharSet.of("­^"), 1, False),
    "quote": af.sft_quote_insertion,
    "option_char": lambda: af.sft_option_char_substitution("-/"),
    "traversal": lambda: af.sft_path_traversal(False),
    "substitute": lambda: af.sft_substitute_slashes(False),
    "extra": lambda: af.sft_extra_slashes(False),
}
ALPHA = "aAsSß/\\.-x\"ˢｂ^­İ"


@pytest.mark.parametrize("name", sorted(TRANSDUCERS))
def test_preimage_agrees_with_image(name):
    """y in T^-1({x})  iff  x in T(y), on generated outputs and on random strings."""
    T = TRANSDUCERS[name]()
    rnd = random.Random(name)
    for _ in range(80):
        y = "".join(rnd.choice(ALPHA) for _ in range(rnd.randint(0, 5)))
        img = sfa.image(sfa.literal(y), T)
        xs = [sfa.random_word(img, rnd, max_len=30) for _ in range(3)]
        xs += ["".join(rnd.choice(ALPHA) for _ in range(rnd.randint(0, 6))) for _ in range(2)]
        for x in filter(lambda v: v is not None, xs):
            assert sfa.preimage(sfa.literal(x), T).accepts(y) == img.accepts(x), (y, x)


def test_preimage_of_a_language():
    T = af.sft_random_case()
    P = sfa.preimage(sfa.union(sfa.literal("AB"), sfa.literal("x")), T)
    assert all(P.accepts(w) for w in ("ab", "Ab", "AB", "X", "x"))
    assert not P.accepts("ac") and not P.accepts("")


def test_word_chain():
    Ts = [TRANSDUCERS[k]() for k in ("insertion", "case", "sed")]
    rnd = random.Random(2)
    for y in ["path", "aAa", "-a/b"]:
        L = sfa.compose_images(sfa.literal(y), Ts)[-1]
        for _ in range(15):
            x = sfa.random_word(L, rnd, max_len=20)
            ch = sfa.word_chain(y, Ts, x)
            assert ch[0] == y and ch[-1] == x
            assert all(sfa.image(sfa.literal(a), T).accepts(b) for a, b, T in zip(ch, ch[1:], Ts))
        assert sfa.word_chain(y, Ts, y + "☃") is None


SED = "\n".join(f"s/{c}/{c.upper()}x|ᵃ/i" for c in "abcdefgh")
PROFILE = af.ToolProfile("t", 0, [
    ("CharacterInsertion", {"AppliesTo": ["argument"], "Probability": "0.5", "Offset": "1",
                            "Characters": list("ab­")}),
    ("RandomCase", {"AppliesTo": ["argument"], "Probability": "0.5"}),
    ("Sed", {"AppliesTo": ["argument"], "Probability": "0.5", "SedStatements": SED})])


def test_closure_budget_falls_back_to_a_superset(monkeypatch):
    cmd = "t -bad"
    exact = PROFILE.closure(cmd)
    with pytest.raises(af.ClosureTooLarge):
        PROFILE.closure(cmd, max_states=3)
    monkeypatch.setattr(af, "CLOSURE_MAX_STATES", 3)
    over, is_exact = PROFILE.closure_sound(cmd)
    assert not is_exact
    assert sfa.included(exact, over)[0] is True
    rnd = random.Random(0)
    seen = {True: 0, False: 0}
    for _ in range(60):
        w = sfa.random_word(over, rnd, max_len=20)
        if w is None:
            continue
        g = PROFILE.generates(cmd, w)
        assert g == exact.accepts(w), w                # exact membership without the closure
        seen[g] += 1
        if g:
            tr = PROFILE.explain(cmd, w)
            ok, why = replay.check({"command": cmd, "witness": w, "trace": tr,
                                    "model": PROFILE.replay_model()})
            assert ok, why
    assert seen[True] and seen[False]                  # the superset is strict here


def test_escapes_confirms_counterexamples(monkeypatch):
    cmd = "t -bad"
    monkeypatch.setattr(af, "CLOSURE_MAX_STATES", 3)
    exact = PROFILE.closure(cmd)
    over, _ = PROFILE.closure_sound(cmd)
    assert PROFILE.escapes(cmd, over) == (True, None)
    # a target containing exactly the generator outputs: never a false counterexample (the
    # superset's other words are refuted one by one; the check may stay undetermined)
    ok, why = PROFILE.escapes(cmd, exact, max_refinements=5)
    assert ok is not False, why
    # a target that misses outputs: every reported counterexample is a generator output
    M = sfa.concat(sfa.literal("t -"), sfa.any_string(CharSet.of("abdBD­")))
    ok, x = PROFILE.escapes(cmd, M)
    assert ok is False and exact.accepts(x) and not M.accepts(x)
