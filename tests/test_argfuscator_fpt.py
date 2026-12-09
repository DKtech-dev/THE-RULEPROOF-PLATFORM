"""ArgFuscator's FilePathTransformer: transducers and independent replay against an oracle.

The oracle transliterates ``FilePathTransformer.GenerateOutput`` (src/Modifiers/
FilePathTransformer.ts) with an explicit left-to-right matcher for each global regular
expression (no regex engine), and enumerates the callbacks' random choices with the do/while
loops bounded by ``K`` iterations.
"""
import importlib.util
import itertools
import os
import random

import pytest

from ruleproof import argfuscator as af, sfa

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "af_replay_fpt", os.path.join(HERE, "..", "independent", "argfuscator-replay", "replay.py"))
replay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(replay)

SL = "\\/"
K = 2


# ----------------------------------------------------------------------------- oracle
def window_matches(s):
    """/([^\\/])([\\/])([^\\/])/g: leftmost, non-overlapping, scanning from lastIndex."""
    out, i = [], 0
    while i + 3 <= len(s):
        if s[i] not in SL and s[i + 1] in SL and s[i + 2] not in SL:
            out.append(i)
            i += 3
        else:
            i += 1
    return out


def run_matches(s):
    """/(?<!:)(?:[/]+|[\\]+)/g: (start, end) of each match."""
    out, i = [], 0
    while i < len(s):
        if s[i] in SL and (i == 0 or s[i - 1] != ":"):
            j = i
            while j < len(s) and s[j] == s[i]:
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def splice(s, spans, pieces):
    out, last = [], 0
    for (a, b), x in zip(spans, pieces):
        out.append(s[last:a])
        out.append(x)
        last = b
    out.append(s[last:])
    return "".join(out)


def traversal(s, p):
    opts = lambda b: [k + b + ".." + b for k in af.PATH_KEYWORDS] + ["." + b]
    ms = window_matches(s)
    per = []
    for i in ms:
        a, b, c = s[i], s[i + 1], s[i + 2]
        reps = {a + b + "".join(seq) + c for n in range(1, K + 1)
                for seq in itertools.product(opts(b), repeat=n)}
        per.append(sorted(reps | ({s[i:i + 3]} if p < 1 else set())))
    return {splice(s, [(i, i + 3) for i in ms], ch) for ch in itertools.product(*per)}


def substitute(s, p):
    ms = run_matches(s)
    per = []
    for a, b in ms:
        same = s[a:b]
        other = ("/" if same[0] == "\\" else "\\") * len(same)
        per.append([same] if a == 0 else ([other] if p >= 1 else [same, other]))
    return {splice(s, ms, ch) for ch in itertools.product(*per)}


def extra(s, p):
    ms = window_matches(s)
    per = []
    for i in ms:
        a, b, c = s[i], s[i + 1], s[i + 2]
        reps = {a + b * (n + 1) + c for n in range(1, K + 1)}
        per.append(sorted(reps | ({s[i:i + 3]} if p < 1 else set())))
    out = {splice(s, [(i, i + 3) for i in ms], ch) for ch in itertools.product(*per)}
    return out | ({s} if p < 1 else set())


def prefix(s):
    if not s.startswith("/"):
        return {s}
    return {x + "/.." * x.count("/") + s for x in af.PATH_KEYWORDS_NIX}


def oracle(s, flags, p):
    cur = {s}
    if flags["PathTraversal"]:
        cur = {o for x in cur for o in (prefix(x) if flags["ValidFilePaths"] else traversal(x, p))}
    if flags["SubstituteSlashes"]:
        cur = {o for x in cur for o in substitute(x, p)}
    if flags["ExtraSlashes"]:
        cur = {o for x in cur for o in extra(x, p)}
    return cur


ALPHA = "a:\\/.x"


def tokens(seed, n=40, maxlen=7):
    rnd = random.Random(seed)
    out = {"".join(rnd.choice(ALPHA) for _ in range(rnd.randint(1, maxlen))) for _ in range(n)}
    return sorted(out | {"c:\\a\\b", "\\\\s\\h", "http://x/y", "a/b/c/d", "/a", "a:/\\b",
                         "/usr\\x", "a\\\\b"})


def params(flags, p):
    d = {"AppliesTo": ["command"], "Probability": str(p)}
    d.update({k: v for k, v in flags.items() if v is not None})
    return d


FLAGS = [dict(zip(("PathTraversal", "SubstituteSlashes", "ExtraSlashes", "ValidFilePaths"), v))
         for v in [(True, True, True, False), (True, False, False, False), (False, True, False, False),
                   (False, False, True, False), (True, True, True, True), (True, True, False, None)]]


def stages(flags, p):
    prof = af.ToolProfile("t", 0, [("FilePathTransformer", params(flags, p))])
    return [T for n, _, T in prof.transducers()]


SINGLE = {"PathTraversal": (lambda s, p: traversal(s, p)),
          "SubstituteSlashes": (lambda s, p: substitute(s, p)),
          "ExtraSlashes": (lambda s, p: extra(s, p))}


@pytest.mark.parametrize("which", ["PathTraversal", "SubstituteSlashes", "ExtraSlashes", "ValidFilePaths"])
@pytest.mark.parametrize("p", [0.5, 1.0])
def test_each_rewrite_against_oracle(which, p):
    """Each rewrite alone: every bounded generator output is accepted, and every output of
    the transducer within the bound is a generator output."""
    flags = {"PathTraversal": which in ("PathTraversal", "ValidFilePaths"),
             "SubstituteSlashes": which == "SubstituteSlashes",
             "ExtraSlashes": which == "ExtraSlashes", "ValidFilePaths": which == "ValidFilePaths"}
    rnd = random.Random(3)
    (T,) = stages(flags, p)
    for tok in tokens(11):
        L = sfa.image(sfa.literal(tok), T)
        want = oracle(tok, flags, p)
        for o in want:
            assert L.accepts(o), (tok, o)
        for _ in range(25):
            w = sfa.random_word(L, rnd, max_len=4 * len(tok) + 60)
            if w is None:
                continue
            # every loop iteration adds at least one character: an output at most K
            # characters longer is within the oracle's bound
            if len(w) - len(tok) <= K:
                assert w in want, (tok, w)
            assert replay_chain(tok, w, flags, p), (tok, w)


@pytest.mark.parametrize("flags", FLAGS, ids=lambda f: "".join("TSEV"[i] for i, v in enumerate(f.values()) if v))
def test_composition_is_checked_step_by_step(flags):
    """All enabled rewrites in order: sampled outputs have a chain every step of which the
    replay confirms; short tokens are compared with the oracle (loops bounded by one)."""
    global K
    flags = {k: bool(v) for k, v in flags.items()}
    rnd = random.Random(5)
    for tok in tokens(13, n=25, maxlen=4):
        L = sfa.literal(tok)
        for T in stages(flags, 0.5):
            L = sfa.image(L, T)
        k0, K = K, 1
        try:
            want = oracle(tok, flags, 0.5)
        finally:
            K = k0
        for o in want:
            assert L.accepts(o), (tok, o)
        for _ in range(15):
            w = sfa.random_word(L, rnd, max_len=4 * len(tok) + 60)
            if w is not None:
                assert replay_chain(tok, w, flags, 0.5), (tok, w)


def replay_chain(tok, w, flags, p):
    """The model's chain of intermediate values for w (as explain() produces it), each step
    confirmed by the replay's independent, unbounded checks."""
    prm = params(flags, p)
    fs = replay.fpt_steps(prm)
    Ts = stages(flags, p)
    if not Ts:
        return w == tok
    chain = sfa.chain_preimage(sfa.compose_images(sfa.literal(tok), Ts), Ts, w)
    return (chain is not None and chain[0] == tok
            and all(f(chain[k], chain[k + 1], prm) for k, f in enumerate(fs)))


@pytest.mark.parametrize("p", [0.5, 1.0])
def test_replay_against_oracle(p):
    prm = {"Probability": str(p), "PathTraversal": True, "SubstituteSlashes": True, "ExtraSlashes": True}
    rnd = random.Random(9)
    for tok in tokens(17, n=30, maxlen=6):
        for f, check in ((lambda s: traversal(s, p), replay.can_traverse),
                         (lambda s: substitute(s, p), replay.can_substitute),
                         (lambda s: extra(s, p), replay.can_extra)):
            outs = f(tok)
            for o in outs:
                assert check(tok, o, prm), (tok, o, check.__name__)
            # mutations of outputs that keep the length budget are refuted unless generated
            for o in list(outs)[:20]:
                for _ in range(3):
                    i = rnd.randrange(len(o))
                    m = o[:i] + rnd.choice("\\/.a") + o[i + 1:]
                    if m not in outs and len(m) - len(tok) <= 2:
                        assert not check(tok, m, prm), (tok, m, check.__name__)


def test_known_outputs():
    flags = {"PathTraversal": True, "SubstituteSlashes": True, "ExtraSlashes": True, "ValidFilePaths": False}
    L = sfa.literal("c:\\windows\\temp\\x.exe")
    for T in stages(flags, 0.5):
        L = sfa.image(L, T)
    for o in ["c:\\windows\\debug\\..\\temp\\x.exe", "c:\\windows/temp/x.exe",
              "c:\\windows\\\\\\temp\\x.exe", "c:\\windows\\.\\.\\temp\\x.exe",
              "c:\\windows/temp\\x.exe"]:
        assert L.accepts(o), o
    # the slash after "c:" is never substituted (look-behind), and a window keeps its slash
    assert not L.accepts("c:/windows\\temp\\x.exe")
    # windows are non-overlapping: in "a\\b\\c" the second slash is not in a match
    L = sfa.literal("a\\b\\c")
    for T in stages({"PathTraversal": False, "SubstituteSlashes": False, "ExtraSlashes": True,
                     "ValidFilePaths": False}, 0.5):
        L = sfa.image(L, T)
    assert L.accepts("a\\\\b\\c") and not L.accepts("a\\b\\\\c")
