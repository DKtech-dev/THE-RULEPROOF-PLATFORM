"""Proof-carrying certificates (RULEPROOF INFINITY): toy claims are VERIFIED by the
Coq-extracted checker, and tampered or forged certificates are REJECTED."""
import os
import subprocess

import pytest

from ruleproof import pcert, sfa
from ruleproof.charset import CharSet

ROOT = os.path.join(os.path.dirname(__file__), "..")
CHECK = os.path.join(ROOT, "pcc", "pcc-check")

pytestmark = pytest.mark.skipif(not os.access(CHECK, os.X_OK),
                                reason="pcc/pcc-check not built (make -C pcc)")


def check(text, tmp_path):
    p = tmp_path / "c.pcc"
    p.write_text(text)
    r = subprocess.run([CHECK, str(p)], capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout.strip()


@pytest.fixture
def toy():
    # L = a b*;  T inserts any number of 'c' anywhere (copying every other character)
    L = sfa.concat(sfa.literal("a"), sfa.star(sfa.literal("b")))
    T = sfa.SFT()
    q = T.new()
    T.start = {q}
    T.final = {q}
    T.add(q, sfa.ANY, ("copy",), q)
    T.add(q, None, ("str", "c"), q)
    P = pcert.Partition(L.charsets() + [CharSet.of("c")], singles="c")
    return P, pcert.cnfa_of(L, P), pcert.csft_of(T, P)


def test_not_robust_has_counterexample(toy):
    P, A, T = toy
    txt, cex = pcert.robust_certificate(P, A, [T])
    assert txt is None and cex is not None


def test_robust_verified(toy, tmp_path):
    P, _, T = toy
    A2 = pcert.cnfa_of(sfa.any_string(), P)
    txt, cex = pcert.robust_certificate(P, A2, [T])
    assert cex is None
    assert check(txt, tmp_path) == (0, "VERIFIED robust")


def test_least_repair_verified(toy, tmp_path):
    P, A, T = toy
    H, _ = pcert.least_repair(P, A, [T])
    txt, _ = pcert.repair_certificate(P, A, H, [T], least=True)
    assert check(txt, tmp_path) == (0, "VERIFIED least")


def test_evadable_verified(toy, tmp_path):
    P, A, T = toy
    txt, _ = pcert.evadable_certificate(P, A, [T], "ab", ["acb"])
    assert check(txt, tmp_path) == (0, "VERIFIED evadable")


def test_tampered_bisimulation_rejected(toy, tmp_path):
    P, A, T = toy
    H, _ = pcert.least_repair(P, A, [T])
    txt, _ = pcert.repair_certificate(P, A, H, [T], least=True)
    lines = txt.split("\n")
    i = next(i for i, l in enumerate(lines) if l.startswith("m "))
    code, out = check("\n".join(lines[:i] + lines[i + 1:]), tmp_path)
    assert code == 1 and out.startswith("REJECTED")


def test_forged_robust_rejected(toy, tmp_path):
    P, A, T = toy
    ch = pcert.Chain(P, A, [T])
    c = pcert.Certificate(P)
    st = ch.write(c)
    c.inv("INV", [(q, [0]) for q in range(len(ch.last))])
    c.claim("robust", "A", st, "INV")
    code, out = check(c.text(), tmp_path)
    assert code == 1 and out.startswith("REJECTED")


def test_malformed_class_table(toy, tmp_path):
    P, A, T = toy
    H, _ = pcert.least_repair(P, A, [T])
    txt, _ = pcert.repair_certificate(P, A, H, [T], least=True)
    lines = [l for l in txt.split("\n") if not l.startswith("class ")]
    code, out = check("\n".join(lines), tmp_path)
    assert code == 2 and out.startswith("MALFORMED")


def _accepts(N, w):
    S = pcert._eclose(N, N.init)
    for k in w:
        S = pcert._post(N, S, k)
    return bool(S & N.fin)


def test_multi_character_flip_least_is_exact(tmp_path):
    """Regression (internal review finding 1): the flip of 'ß' writes "SS". If 'S' shared a
    class with 'I', the class-level least repair would also accept "II" and "IS", which no
    character-level run produces. Characters written by multi-character flips are singletons."""
    L = sfa.literal("ß")
    T = sfa.SFT()
    q = T.new()
    T.start = {q}
    T.final = {q}
    T.add(q, sfa.ANY, ("copy",), q)
    T.add(q, sfa.ANY, ("flip",), q)
    sets = L.charsets() + [g for row in T.trans for g, _, _ in row if g is not None]
    P = pcert.Partition(sets, "", flip=True)
    A = pcert.cnfa_of(L, P)
    CT = pcert.csft_of(T, P)
    H, _ = pcert.least_repair(P, A, [CT])
    txt, _ = pcert.repair_certificate(P, A, H, [CT], least=True)
    assert check(txt, tmp_path) == (0, "VERIFIED least")
    exact = {"ß", "SS"}
    for s in ["ß", "SS", "II", "IS", "SI", "ſſ", "ss", "S"]:
        assert _accepts(H, P.word(s)) == (s in exact), s


ALPHA = "aAsSßſKkKıIiİ^\"ﬀfF"


def _rand_lang(rnd):
    parts = []
    for _ in range(rnd.randint(1, 3)):
        r = rnd.random()
        if r < 0.5:
            parts.append(sfa.literal("".join(rnd.choice(ALPHA) for _ in range(rnd.randint(1, 2)))))
        elif r < 0.8:
            parts.append(sfa.star(sfa.literal(rnd.choice(ALPHA))))
        else:
            parts.append(sfa.any_string(CharSet.of(rnd.choice(ALPHA))))
    m = sfa.concat(*parts)
    if rnd.random() < 0.3:
        m = sfa.union(m, sfa.literal(rnd.choice(ALPHA)))
    return m


def _rand_sft(rnd):
    T = sfa.SFT()
    q = T.new()
    T.start = {q}
    T.final = {q}
    T.add(q, sfa.ANY, ("copy",), q)
    kind = rnd.choice(["flip", "insert", "set"])
    if kind == "flip":
        T.add(q, sfa.ANY, ("flip",), q)
    elif kind == "insert":
        T.add(q, None, ("str", rnd.choice(["^", "\"", "SS"])), q)
    else:
        T.add(q, CharSet.of(rnd.choice(ALPHA)), ("set", CharSet.of("aA")), q)
    return T


def _words(n):
    out = [""]
    layer = [""]
    for _ in range(n):
        layer = [w + c for w in layer for c in ALPHA]
        out += layer
    return out


def test_class_abstraction_differential(tmp_path):
    """Proposition A, empirically: for random small languages and chains of one or two
    transducers (copy, case flip incl. multi-character flips, insertion, set output), the
    class-level least repair accepts the class word of x iff x is in the character-level
    L | T2(T1(L)) for every word up to length 3 over a case-tricky alphabet."""
    import random
    rnd = random.Random(20261205)
    words = _words(3)
    for trial in range(60):
        L = _rand_lang(rnd)
        Ts = [_rand_sft(rnd) for _ in range(rnd.randint(1, 2))]
        img = L
        for T in Ts:
            img = sfa.image(img, T, multi_flip="exact")
        sets = list(L.charsets())  # wide classes: unrelated characters share a class
        singles = ""
        for T in Ts:
            for row in T.trans:
                for g, o, _ in row:
                    if g is not None:
                        sets.append(g)
                    if o[0] == "set":
                        sets.append(o[1])
                    if o[0] == "str":
                        singles += o[1]
        P = pcert.Partition(sets, singles, flip=True)
        A = pcert.cnfa_of(L, P)
        txt, H, _ = pcert.least_certificate(P, A, [pcert.csft_of(T, P) for T in Ts])
        assert check(txt, tmp_path) == (0, "VERIFIED least"), trial
        for x in words:
            want = L.accepts(x) or img.accepts(x)
            assert _accepts(H, P.word(x)) == want, (trial, x)


def test_least_certificate_with_epsilon_edges(tmp_path):
    """Regression: least-mode invariants must be epsilon-closed. An automaton with epsilon
    edges (from a union and a star) is certified by least_certificate; the naive identity
    invariant (q, [2q]) is REJECTED by the checker."""
    L = sfa.union(sfa.concat(sfa.literal("a"), sfa.star(sfa.literal("b"))), sfa.literal("ss"))
    T = sfa.SFT()
    q = T.new()
    T.start = {q}
    T.final = {q}
    T.add(q, sfa.ANY, ("copy",), q)
    T.add(q, None, ("str", "^"), q)
    P = pcert.Partition(L.charsets(), "^")
    A = pcert.cnfa_of(L, P)
    assert any(lab is None for row in A.edges for lab, _ in row), "test needs epsilon edges"
    txt, H, ch = pcert.least_certificate(P, A, [pcert.csft_of(T, P)])
    assert check(txt, tmp_path) == (0, "VERIFIED least")
    naive = pcert.Certificate(P)
    st = ch.write(naive)
    naive.nfa("H", H)
    naive.inv("INV1", [(q, [2 * q]) for q in range(len(A))])
    naive.inv("INV3", [(q, [2 * q + 1]) for q in range(len(ch.last))])
    naive.inv("INV5", [(q, [q]) for q in range(len(H))])
    naive.claim("least", "A", "H", st, "INV1", "INV3", "INV5")
    code, out = check(naive.text(), tmp_path)
    assert code == 1 and out == "REJECTED least"


def _stage_sets(L, Ts):
    sets = list(L.charsets())
    singles = ""
    for T in Ts:
        for row in T.trans:
            for g, o, _ in row:
                if g is not None:
                    sets.append(g)
                if o[0] == "set":
                    sets.append(o[1])
                if o[0] == "str":
                    singles += o[1]
    return sets, singles


def test_check_wf_accepts_producer_partitions():
    """The independent Proposition A check (pcert.check_wf) passes on every partition the
    producer builds for the random chains of the differential test."""
    import random
    rnd = random.Random(20261205)
    for trial in range(60):
        L = _rand_lang(rnd)
        Ts = [_rand_sft(rnd) for _ in range(rnd.randint(1, 2))]
        sets, singles = _stage_sets(L, Ts)
        P = pcert.Partition(sets, singles, flip=True)
        n = pcert.check_wf(P, [("restrict", L)] + [("sft", T) for T in Ts])
        assert n["transitions"] >= 1, trial


def _flip_stage():
    T = sfa.SFT()
    q = T.new()
    T.start = {q}
    T.final = {q}
    T.add(q, sfa.ANY, ("flip",), q)
    return T


def test_check_wf_rejects_the_r1_1_partition():
    """Internal-review finding R1-1: the 'S' written by the flip of 'ß' shared a class with 'I'.
    check_wf must reject such a partition (a multi-character flip writes a non-singleton class,
    or a flip image is not one class)."""
    T = _flip_stage()
    P = pcert.Partition([CharSet.of("ßSI"), CharSet.of("si")], "", flip=True)
    pcert.check_wf(P, [("sft", T)])                       # the producer's refinement is fine
    bad = pcert.Partition([CharSet.of("ßSI"), CharSet.of("si")], "", flip=False)
    merged = [c for c in bad.classes]
    bad._set(merged)                                      # unrefined: {ß, S, I} is one class
    with pytest.raises(pcert.WFError):
        pcert.check_wf(bad, [("sft", T)])


def test_check_wf_rejects_non_onto_flip():
    """A class {a} whose flip 'A' lies in the class {A, B}: the image is not the whole target
    class, so the class-level image would over-approximate ('B' is not a flip of 'a')."""
    T = sfa.SFT()
    q = T.new()
    T.start = {q}
    T.final = {q}
    T.add(q, CharSet.of("a"), ("flip",), q)
    P = pcert.Partition([CharSet.of("a"), CharSet.of("AB")], "", flip=False)
    with pytest.raises(pcert.WFError, match="not onto"):
        pcert.check_wf(P, [("sft", T)])
    good = pcert.Partition([CharSet.of("a"), CharSet.of("AB")], "", flip=True)
    pcert.check_wf(good, [("sft", T)])


def test_check_wf_rejects_wide_string_class():
    T = sfa.SFT()
    q = T.new()
    T.start = {q}
    T.final = {q}
    T.add(q, None, ("str", "^"), q)
    P = pcert.Partition([CharSet.of("^x")], "", flip=False)
    with pytest.raises(pcert.WFError, match="string output"):
        pcert.check_wf(P, [("sft", T)])


def _one_insert_sft(ch):
    """Inserts the string ch at most once, anywhere."""
    T = sfa.SFT()
    q0, q1 = T.new(), T.new()
    T.start = {q0}
    T.final = {q0, q1}
    T.add(q0, sfa.ANY, ("copy",), q0)
    T.add(q1, sfa.ANY, ("copy",), q1)
    T.add(q0, None, ("str", ch), q1)
    return T


def test_closure_refutation_certified(tmp_path):
    """E3 refutation: the least repair H of {a} against 'insert ^ at most once' is
    {a, ^a, a^}; re-applying the attacker gives ^^a, so H is not closed. The refutation is an
    'evadable' certificate of H against itself, VERIFIED by the extracted checker."""
    import random
    L = sfa.literal("a")
    T = _one_insert_sft("^")
    sets, singles = _stage_sets(L, [T])
    P = pcert.Partition(sets, singles, flip=False)
    pcert.check_wf(P, [("restrict", L), ("sft", T)])
    A = pcert.cnfa_of(L, P)
    sfts = [pcert.csft_of(T, P)]
    _, H, ch = pcert.least_certificate(P, A, sfts)
    words = pcert.sample_words(ch.last, 10, random.Random(1))
    assert words
    text, info = pcert.closure_refutation(P, H, sfts, words)
    assert text is not None, info
    assert check(text, tmp_path) == (0, "VERIFIED evadable")


def test_closure_refutation_multi_stage(tmp_path):
    """Two stages (insert '^' once, then insert '"' once): tracing the witness back through
    the inverse of the second stage gives a checkable certificate."""
    import random
    L = sfa.literal("ab")
    Ts = [_one_insert_sft("^"), _one_insert_sft('"')]
    sets, singles = _stage_sets(L, Ts)
    P = pcert.Partition(sets, singles, flip=False)
    A = pcert.cnfa_of(L, P)
    sfts = [pcert.csft_of(T, P) for T in Ts]
    _, H, ch = pcert.least_certificate(P, A, sfts)
    words = pcert.sample_words(ch.last, 20, random.Random(2))
    text, info = pcert.closure_refutation(P, H, sfts, words)
    assert text is not None, info
    assert check(text, tmp_path) == (0, "VERIFIED evadable")


def test_closure_refutation_none_when_closed():
    """Case flipping of ASCII letters is an involution: the least repair of {ab} is
    {ab, aB, Ab, AB}, which is closed. No sampled word refutes closure."""
    import random
    L = sfa.literal("ab")
    T = sfa.SFT()
    q = T.new()
    T.start = {q}
    T.final = {q}
    T.add(q, sfa.ANY, ("copy",), q)
    T.add(q, CharSet.of("abAB"), ("flip",), q)
    sets, singles = _stage_sets(L, [T])
    P = pcert.Partition(sets, singles, flip=True)
    A = pcert.cnfa_of(L, P)
    sfts = [pcert.csft_of(T, P)]
    _, H, ch = pcert.least_certificate(P, A, sfts)
    words = pcert.sample_words(ch.last, 20, random.Random(3))
    assert words
    text, info = pcert.closure_refutation(P, H, sfts, words)
    assert text is None and info["tested"] == len(words)


def test_set_clears_flip_word_cache():
    """Internal review R3-2: _flip_word caches per partition; replacing the classes must drop
    the cache, or csft_of writes flip words for the old classes."""
    P = pcert.Partition([CharSet.of("aA")], "", flip=True)
    k = P.cls("a")
    pcert._flip_word(P, k)
    assert P.__dict__.get("_fw_cache")
    P._set(list(P.classes))
    assert not P.__dict__.get("_fw_cache")


def test_check_csft_accepts_producer_output():
    """The emitted class transducers equal the independently derived abstraction for every
    random chain of the differential test (copy, flip incl. multi-character, insertion, set)."""
    import random
    rnd = random.Random(20261206)
    for trial in range(80):
        L = _rand_lang(rnd)
        Ts = [_rand_sft(rnd) for _ in range(rnd.randint(1, 2))]
        sets, singles = _stage_sets(L, Ts)
        P = pcert.Partition(sets, singles, flip=True)
        for T in Ts:
            pcert.check_csft(P, "sft", T, pcert.csft_of(T, P))
        pcert.check_csft(P, "restrict", L, pcert.csft_restrict(L, P))


def test_check_csft_rejects_tampered_output():
    """Each kind of producer error is caught: a wrong set output, a flip written as a copy, a
    dropped chain step, and a stale flip word (the R3-2 scenario)."""
    T = _flip_stage()
    P = pcert.Partition([CharSet.of("aA"), CharSet.of("ßS")], "", flip=True)
    C = pcert.csft_of(T, P)
    pcert.check_csft(P, "sft", T, C)
    # 1. turn one single-class set output into a copy (or a copy into a set)
    bad = pcert.csft_of(T, P)
    for t in range(len(bad.edges)):
        for i, (g, o, t2) in enumerate(bad.edges[t]):
            if o[0] == "S" and g is not None:
                bad.edges[t][i] = (g, ("C",), t2)
                break
        else:
            continue
        break
    with pytest.raises(pcert.WFError):
        pcert.check_csft(P, "sft", T, bad)
    # 2. drop the last step of the multi-character chain (ß -> S S becomes ß -> S)
    bad2 = pcert.csft_of(T, P)
    fresh = len(T)
    if len(bad2.edges) > fresh:
        g, o, t2 = bad2.edges[fresh][0]
        bad2.edges[fresh][0] = (g, ("N",), t2)
        with pytest.raises(pcert.WFError):
            pcert.check_csft(P, "sft", T, bad2)
    # 3. the R3-2 scenario: flip words cached for an old class table (cache forced back in,
    #    since _set now clears it), check_csft must reject the transducer written with them
    T3 = _flip_stage()
    P3 = pcert.Partition([CharSet.of("a"), CharSet.of("A")], "", flip=True)
    pcert.csft_of(T3, P3)
    stale = dict(P3.__dict__["_fw_cache"])
    P2 = pcert.Partition([CharSet.of("b"), CharSet.of("B"), CharSet.of("a"), CharSet.of("A")], "",
                         flip=True)
    P3._set(list(P2.classes))
    pcert.check_wf(P3, [("sft", T3)])                     # the character-level stage is fine
    P3.__dict__["_fw_cache"] = stale
    with pytest.raises(pcert.WFError, match="differs"):
        pcert.check_csft(P3, "sft", T3, pcert.csft_of(T3, P3))
    P3.__dict__.pop("_fw_cache")
    pcert.check_csft(P3, "sft", T3, pcert.csft_of(T3, P3))
