"""The regex translation is validated against Python's own `re` (the defining semantics)."""

import re

import pytest
from hypothesis import given, settings, strategies as st, HealthCheck

from sigmaoracle import charset as CS
from sigmaoracle import ir
from sigmaoracle.errors import Unsupported
from sigmaoracle.regexfrag import translate, python_flags

SAMPLE_CPS = sorted(set(range(0, 0x3000)) | set(range(0x3000, 0x110000, 97))
                    | {0x130, 0x131, 0x17F, 0x212A, 0x212B, 0x1E9E, 0xDF, 0xFF, 0x178,
                       0x2028, 0x2029, 0x85, 0xA0, 0x1680, 0x10400, 0x10428, 0x2FFFF, 0x30000})

CLASSES = [".", "a", "K", "k", "[a-z]", "[^a-z]", "[A-z]", "\\w", "\\W", "\\d", "\\D", "\\s", "\\S",
           "[^\\W\\d]", "[\\w-]", "[^K]", "[k-m]", "ſ", "[à-ÿ]", "[^\\s]", "\\x00",
           "[\\x00-\\x7f]", "K", "[\\[\\]]", "[^\n]", "\\n"]


def _single_char_set(lang):
    # translate() yields  .* C .*  for a one-char pattern; extract C from the search language
    assert lang[0] == "cat"
    mids = [x for x in lang[1] if x != ir.SIGMA_STAR]
    assert len(mids) == 1
    m = mids[0]
    if m[0] == "str":
        return ((ord(m[1]), ord(m[1])),)
    assert m[0] == "set", m
    return m[1]


@pytest.mark.parametrize("pat", CLASSES)
@pytest.mark.parametrize("i", [False, True])
@pytest.mark.parametrize("s", [False, True])
def test_char_class_semantics(pat, i, s):
    cset = _single_char_set(translate(pat, i, s))
    rx = re.compile(pat, python_flags(i, s))
    for cp in SAMPLE_CPS:
        assert (rx.fullmatch(chr(cp)) is not None) == CS.contains(cset, cp), (pat, i, s, hex(cp))


# ---- random regexes from the admitted fragment --------------------------------------
ATOMS = ["a", "b", "A", "K", "k", "K", "\\n", ".", "[ab]", "[^a]", "[a-c]", "\\d", "\\w",
         "\\s", "\\W", "\\-", "x"]
ALPHA = ["a", "b", "A", "B", "K", "k", "K", "\n", "0", "-", " ", "x", "é"]


def regex_strategy():
    leaf = st.sampled_from(ATOMS)

    def ext(children):
        return st.one_of(
            st.tuples(children, children).map(lambda t: t[0] + t[1]),
            st.tuples(children, children).map(lambda t: "(?:" + t[0] + "|" + t[1] + ")"),
            st.tuples(children, st.sampled_from(["*", "+", "?", "{2}", "{1,3}", "*?", "{0,}"])).map(
                lambda t: "(?:" + t[0] + ")" + t[1]),
            children.map(lambda c: "(" + c + ")"),
        )
    body = st.recursive(leaf, ext, max_leaves=6)
    return st.tuples(st.sampled_from(["", "^", "\\A", "(?:^|-)"]), body,
                     st.sampled_from(["", "$", "\\Z", "(?:$|x)"])).map(lambda t: t[0] + t[1] + t[2])


@settings(max_examples=400, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(regex_strategy(), st.booleans(), st.booleans(),
       st.lists(st.text(alphabet=st.sampled_from(ALPHA), max_size=6), min_size=1, max_size=12))
def test_translation_matches_python_search(pat, i, s, values):
    try:
        lang = translate(pat, i, s)
    except Unsupported:
        return
    mine = re.compile(ir.to_python_regex(lang), re.DOTALL)
    ref = re.compile(pat, python_flags(i, s))
    for v in values:
        assert (ref.search(v) is not None) == (mine.fullmatch(v) is not None), (pat, i, s, v)


def test_anchor_forms_supported():
    for p in ["^a|b$", "(^|\\\\)x\\.exe$", "^(a|b)\\Z", "\\Aabc", "abc$"]:
        translate(p, False, False)
    for p in ["a^b", "a$b", "(^a)*", "\\bx", "(?=x)", "(?<=x)y", "(x)\\1", "(?>x)", "x*+", "(?i:x)"]:
        with pytest.raises(Unsupported):
            translate(p, False, False)
