"""ArgFuscator's Sed modifier: transducers and independent replay against an enumerative oracle.

The oracle is a literal transliteration of ``Sed.GenerateOutput`` (src/Modifiers/Sed.ts) and
``SedStatement.StringIndex`` (src/Types/Sed.ts) that enumerates every outcome of its random
choices (ChooseRandom of the replacement, CoinFlip of its application) over UTF-16 code units, and
marks a run *well-formed* when every replacement replaced an occurrence of the Find string.
"""
import importlib.util
import os
import random

import pytest

from ruleproof import argfuscator as af, sfa

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "af_replay_sed", os.path.join(HERE, "..", "independent", "argfuscator-replay", "replay.py"))
replay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(replay)


# ----------------------------------------------------------------------------- oracle
def to16(s):
    b = s.encode("utf-16-le", "surrogatepass")
    return "".join(chr(int.from_bytes(b[i:i + 2], "little")) for i in range(0, len(b), 2))


def from16(u):
    return u.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "surrogatepass")


def upper16(u):
    return to16("".join(af.js_upper(c) if ord(c) <= 0xFFFF else c for c in from16(u)))


def string_index(st, s):
    if st.ci:
        return upper16(s).find(upper16(to16(st.find)))
    return s.find(to16(st.find))


def index_of(s, f, start):
    return -1 if start > len(s) else s.find(f, start)


def occurrence(st, s, i, first):
    f = to16(st.find)
    w = s[i:i + len(f)]
    if len(w) < len(f):
        return False
    if first and st.ci:
        return all(upper16(a) == upper16(b) for a, b in zip(w, f))
    return w == f


def oracle_statement(content, st, p):
    """{(output, well_formed)} over all runs of the statement's loop on ``content``."""
    f = to16(st.find)
    coins = [True, False] if 0 < p < 1 else ([True] if p >= 1 else [False])
    out = set()

    def run(s, i, first, wf):
        if i < 0:
            out.add((from16(s), wf))
            return
        for r in st.replace:                              # ChooseRandom
            r16 = to16(r)
            for coin in coins:                            # CoinFlip(Probability)
                if coin:
                    s2 = s[:i] + r16 + s[i + len(f):]     # substring clamps like slicing
                    wf2 = wf and occurrence(st, s, i, first)
                else:
                    s2, wf2 = s, wf
                run(s2, index_of(s2, f, i + len(r16) + 1), False, wf2)
    s = to16(content)
    run(s, string_index(st, s), True, True)
    return out


def oracle_modifier(content, stmts, p):
    """Sed.GenerateOutput on one token: the statements matching at the start, in order."""
    s = to16(content)
    matches = [st for st in stmts if string_index(st, s) >= 0]
    res = {(content, True)}
    for st in matches:
        res = {(o, wf and w2) for c, wf in res for o, w2 in oracle_statement(c, st, p)}
    return res


def outputs(m, limit=20000, max_len=60):
    """Every word of a finite language (all characters of every label, unlike the
    representative-per-minterm enumeration of sfa.enumerate_strings)."""
    m = sfa.remove_eps(m)
    out, todo = set(), [(s, "") for s in m.start]
    while todo:
        s, w = todo.pop()
        if s in m.final:
            out.add(w)
            assert len(out) < limit
        assert len(w) < max_len
        for cs, t in m.trans[s]:
            for lo, hi in cs.iv:
                assert hi - lo < 64
                todo.extend((t, w + chr(c)) for c in range(lo, hi + 1))
    return out


def shifted(content, st):
    """A character before the first case-insensitive match upper-cases to several units."""
    if not st.ci:
        return False
    m = af.ci_class(st.find)
    for c in content:
        if c in m:
            return False
        if c in af.expanding():
            return True
    return False


TYPES = ("command", "argument", "value", "path", "url")
ALPHA = "aAbs/ßſK-"
STATEMENTS = [
    af.SedStatement("a", ("x", "yz", ""), True),
    af.SedStatement("a", ("a", "b"), False),
    af.SedStatement("s", ("ˢ",), True),
    af.SedStatement("/", ("／",), False),
    af.SedStatement("k", ("ᵏ",), True),
    af.SedStatement("a", ("\U0001d4fa", "ｑ"), True),     # astral replacement (ipconfig)
    af.SedStatement("ab", ("x", "abab"), True),            # multi-character Find
    af.SedStatement("aa", ("a", ""), False),
    af.SedStatement("/a", ("/package",), True),
]


def tokens(seed, n=60, maxlen=6):
    rnd = random.Random(seed)
    out = {"".join(rnd.choice(ALPHA) for _ in range(rnd.randint(1, maxlen))) for _ in range(n)}
    return sorted(out | {"a", "aa", "aaa", "ßa", "ab", "aab", "abab", "/a/a"})


@pytest.mark.parametrize("st", STATEMENTS, ids=lambda s: f"{s.find}->{'|'.join(s.replace)}{'/i' if s.ci else ''}")
@pytest.mark.parametrize("p", [0.5, 1.0])
def test_statement_transducer_against_oracle(st, p):
    forced = p >= 1
    T = af.sft_sed(st, forced)
    exact = len(st.find) == 1
    for tok in tokens(hash((st, p)) % 1000):
        runs = oracle_statement(tok, st, p)
        wf = {o for o, w in runs if w}
        got = outputs(sfa.image(sfa.literal(tok), T))
        assert wf <= got, (tok, sorted(wf - got))              # sound: every well-formed run
        if exact and not shifted(tok, st):
            assert got == wf, (tok, sorted(got - wf))         # and nothing else
        over = outputs(sfa.image(sfa.literal(tok), af.sft_sed_over(st)))
        assert wf <= over, tok


@pytest.mark.parametrize("st", STATEMENTS, ids=lambda s: f"{s.find}")
@pytest.mark.parametrize("p", [0.5, 1.0])
def test_replay_statement_against_oracle(st, p):
    rnd = random.Random(7)
    for tok in tokens(31, n=30):
        runs = oracle_statement(tok, st, p)
        wf = {o for o, w in runs if w}
        for o in wf:
            assert replay.can_sed_statement(tok, o, st.find, list(st.replace), st.ci, p), (tok, o)
        # everything else the transducers produce, and random strings, are refuted
        cand = outputs(sfa.image(sfa.literal(tok), af.sft_sed_over(st)))
        cand |= {"".join(rnd.choice(ALPHA + "xyzˢ／") for _ in range(len(tok))) for _ in range(20)}
        for o in cand - wf:
            assert not replay.can_sed_statement(tok, o, st.find, list(st.replace), st.ci, p), (tok, o)


PROFILE_SETS = [
    "s/a/ᵃ/i\ns/b/ᵇ/i\ns/s/ˢ/i",
    "s/\\//／/\ns/a/b|c/",                    # 'b' created by an earlier statement
    "s/a/b/i\ns/b/a/i",                        # statements interact both ways
    "s/\\/a/\\/package/i\ns/\\/package/\\/a/i",
    "s/a/x\n\ns/b/y/g",                         # a line that does not compile is skipped
    "s/a/b/\ns/b/c/\ns/c/a/",                  # a chain of created occurrences
]


@pytest.mark.parametrize("text", PROFILE_SETS)
def test_modifier_closure_and_replay(text):
    stmts = af.sed_statements(text)
    p = af.ToolProfile("t", 0, [("Sed", {"AppliesTo": list(TYPES), "Probability": "0.5",
                                         "SedStatements": text})])
    dict(p.modifiers)["Sed"]
    for tok in tokens(5, n=40, maxlen=5):
        if any(c in tok for c in " \"'"):
            continue
        cmd = tok
        try:
            clo = p.closure(cmd)
        except af.OutOfDomain:
            continue
        wf = {o for o, w in oracle_modifier(tok, stmts, 0.5) if w}
        got = outputs(clo)
        assert wf <= got, (tok, sorted(wf - got))             # sound for the whole modifier
        if all(len(st.find) == 1 and not shifted(tok, st) for st in stmts):
            # the statements that match at the start are decided exactly on a literal token
            assert got == wf, (tok, sorted(got - wf))
        for o in got:
            trace = p.explain(cmd, o)
            assert trace is not None, (tok, o)
            doc = {"command": cmd, "witness": o, "trace": trace, "model": p.replay_model()}
            ok, why = replay.check(doc)
            # the replay confirms exactly the generator's well-formed outputs
            assert ok == (o in wf), (tok, o, why)


def test_sed_parse_matches_generator_format():
    text = "\n".join([
        "s/\\/x/\\/uninstall/i",       # escaped '/'
        "s/\\\\/x|\\\\\\\\/",     # escaped backslashes; two replacements
        "s/a//",                          # empty replacement
        "not sed",
        "s/a/b/gi",                       # at most one flag character
        "s/a/b/i\r",                     # '$' is the end of the line
        "",
        "s/a/b/g",
    ])
    st = af.sed_statements(text)
    assert st == [af.SedStatement("/x", ("/uninstall",), True),
                  af.SedStatement("\\", ("x", "\\\\"), False),
                  af.SedStatement("a", ("",), False),
                  af.SedStatement("a", ("b",), False)]
    assert replay.sed_compile(text) == [(s.find, list(s.replace), s.ci) for s in st]


def test_real_profiles_compile_identically():
    models = os.environ.get("ARGFUSCATOR_MODELS")
    if not models or not os.path.isdir(models):
        pytest.skip("ArgFuscator models not available (set ARGFUSCATOR_MODELS)")
    n = 0
    for tool, profiles in af.load_models(models).items():
        for p in profiles:
            params = dict(p.modifiers).get("Sed")
            if params:
                a = [(s.find, list(s.replace), s.ci) for s in af.sed_statements(params["SedStatements"])]
                assert a == replay.sed_compile(params["SedStatements"]), tool
                n += 1
    assert n >= 27


@pytest.mark.parametrize("text", PROFILE_SETS + ["s/a/ᵃ/i\ns/b/ᵇ/i\ns/\\//／/\ns/ab/x/\ns/x/y/"])
def test_merged_over_stages_equal_their_composition(text):
    stmts = af.sed_statements(text)
    for tok in tokens(21, n=30, maxlen=5):
        A = sfa.literal(tok)
        for st in stmts:
            A = sfa.image(A, af.sft_sed_over(st))
        B = sfa.literal(tok)
        for T in af._sed_over_stages(stmts):
            B = sfa.image(B, T)
        assert outputs(A) == outputs(B), tok
