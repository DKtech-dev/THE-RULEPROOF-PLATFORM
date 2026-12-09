"""PCC 2: character-level stages checked by the Coq-extracted checker (formal/theories/CharStage.v).

The checker derives each class transducer as alpha of the character transducer in the
certificate and decides the conditions of Proposition A itself. Producer certificates are
VERIFIED; certificates whose character-level data contradicts the class abstraction are
REJECTED."""
import os
import random
import re
import subprocess

import pytest

from ruleproof import pcert, sfa
from ruleproof.charset import CharSet

ROOT = os.path.join(os.path.dirname(__file__), "..")
CHECK = os.environ.get("PCC_CHECK", os.path.join(ROOT, "pcc", "pcc-check"))


def _supports_pcc2():
    if not os.access(CHECK, os.X_OK):
        return False
    r = subprocess.run([CHECK], input="PCC 9\n", capture_output=True, text=True, encoding="utf-8")
    return "PCC 2" in r.stdout


pytestmark = pytest.mark.skipif(not _supports_pcc2(),
                                reason="pcc/pcc-check without PCC 2 support (make -C pcc)")


def check(text, tmp_path):
    p = tmp_path / "c.pcc"
    p.write_text(text)
    r = subprocess.run([CHECK, str(p)], capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout.strip()


def _stages(P, stages):
    cs, ccs = [], []
    for kind, obj in stages:
        if kind == "restrict":
            cs.append(pcert.csft_restrict(obj, P))
            ccs.append(pcert.ccsft_restrict(obj, P))
        else:
            cs.append(pcert.csft_of(obj, P))
            ccs.append(pcert.ccsft_of(obj, P))
    return cs, ccs


def _flip_sft():
    T = sfa.SFT()
    q = T.new()
    T.start = {q}
    T.final = {q}
    T.add(q, sfa.ANY, ("copy",), q)
    T.add(q, sfa.ANY, ("flip",), q)
    return T


def _insert_sft(s="c"):
    T = sfa.SFT()
    q = T.new()
    T.start = {q}
    T.final = {q}
    T.add(q, sfa.ANY, ("copy",), q)
    T.add(q, None, ("str", s), q)
    return T


def _partition(L, stages):
    sets, singles, flip = list(L.charsets()), [], False
    for kind, obj in stages:
        if kind == "restrict":
            sets.extend(obj.charsets())
            continue
        for row in obj.trans:
            for g, o, _ in row:
                if g is not None:
                    sets.append(g)
                if o[0] == "set":
                    sets.append(o[1])
                elif o[0] == "str":
                    singles.append(o[1])
                elif o[0] == "flip":
                    flip = True
    return pcert.Partition(sets, "".join(singles), flip)


def _least(L, stages):
    P = _partition(L, stages)
    cs, ccs = _stages(P, stages)
    A = pcert.cnfa_of(L, P)
    H, _ = pcert.least_repair(P, A, cs)
    txt, why = pcert.repair_certificate(P, A, H, cs, least=True, ccs=ccs)
    assert txt is not None, why
    return txt


def test_robust_c_verified(tmp_path):
    L = sfa.any_string()
    stages = [("sft", _insert_sft())]
    P = _partition(L, stages)
    cs, ccs = _stages(P, stages)
    txt, cex = pcert.robust_certificate(P, pcert.cnfa_of(L, P), cs, ccs=ccs)
    assert cex is None and txt.startswith("PCC 2")
    assert check(txt, tmp_path) == (0, "VERIFIED robust_c")


def test_least_c_with_multi_character_flip(tmp_path):
    """The R1-1 case (U+00DF flips to "SS") as a character-level certificate."""
    txt = _least(sfa.literal("ß"), [("sft", _flip_sft())])
    assert check(txt, tmp_path) == (0, "VERIFIED least_c")


def test_least_c_with_restrict_and_flip(tmp_path):
    L = sfa.concat(sfa.literal("a"), sfa.star(sfa.literal("k")))
    stages = [("restrict", sfa.any_string(CharSet([(0, 0xFFFF)]))), ("sft", _flip_sft()),
              ("sft", _insert_sft("^"))]
    assert check(_least(L, stages), tmp_path) == (0, "VERIFIED least_c")


def _tamper(txt, pattern, repl):
    new, n = re.subn(pattern, repl, txt, count=1, flags=re.M)
    assert n == 1, pattern
    return new


def test_wrong_guard_characters_rejected(tmp_path):
    txt = _least(sfa.concat(sfa.literal("a"), sfa.star(sfa.literal("b"))), [("sft", _flip_sft())])
    # widen the character intervals of the first guard by one code point past its end
    m = re.search(r"^guard (\d+) (\S+) (\S+)$", txt, re.M)
    lo, hi = m.group(2).split(",")[0].split("-")
    bad = _tamper(txt, r"^guard 0 \S+ ", f"guard 0 {lo}-{int(hi) + 1}"
                  f"{',' + ','.join(m.group(2).split(',')[1:]) if ',' in m.group(2) else ''} ")
    assert check(bad, tmp_path)[0] == 1


def test_wrong_flip_table_rejected(tmp_path):
    txt = _least(sfa.literal("k"), [("sft", _flip_sft())])
    # 'k' (107) flips to 'K' (75); make it flip to 'Q' (81) instead
    bad = _tamper(txt, r"^flip 107 75$", "flip 107 81")
    assert check(bad, tmp_path)[0] == 1


def test_missing_flip_entry_rejected(tmp_path):
    txt = _least(sfa.literal("k"), [("sft", _flip_sft())])
    bad = _tamper(txt, r"^flip 75 107\n", "")
    assert check(bad, tmp_path)[0] == 1


def test_wrong_set_output_rejected(tmp_path):
    txt = _least(sfa.literal("a"), [("sft", _insert_sft("q"))])
    # the inserted 'q' (113) becomes 'r' (114), which is not in the singleton class of 'q'
    bad = _tamper(txt, r"^out (\d+) S:113-113:", r"out \1 S:114-114:")
    assert check(bad, tmp_path)[0] == 1


def test_differential_against_pcc1(tmp_path):
    """On random small instances, a PCC 2 certificate is VERIFIED exactly when the PCC 1
    certificate for the same chain is."""
    rnd = random.Random(7)
    alpha = "aAsSßſKkKıIiİ^\"ﬀfF"
    for _ in range(25):
        lit = "".join(rnd.choice(alpha) for _ in range(rnd.randint(1, 3)))
        L = sfa.concat(sfa.literal(lit), sfa.star(sfa.literal(rnd.choice(alpha))))
        stages = [("sft", rnd.choice([_flip_sft(), _insert_sft(rnd.choice(["^", "SS", "c"]))]))]
        P = _partition(L, stages)
        cs, ccs = _stages(P, stages)
        A = pcert.cnfa_of(L, P)
        H, _ = pcert.least_repair(P, A, cs)
        t1, _ = pcert.repair_certificate(P, A, H, cs, least=True)
        t2, _ = pcert.repair_certificate(P, A, H, cs, least=True, ccs=ccs)
        assert check(t1, tmp_path)[1] == "VERIFIED least"
        assert check(t2, tmp_path)[1] == "VERIFIED least_c", lit


def test_dangling_and_duplicate_entries_malformed(tmp_path):
    """R5-3, R5-5, R5-1: dangling indices, repeated flip keys and a non-N output 0 are MALFORMED
    (exit 2), not silently given a default."""
    txt = _least(sfa.literal("k"), [("sft", _flip_sft())])
    assert re.search(r"^out 0 N$", txt, re.M)
    for pat, repl in [(r"^kind 0 (\S+) (\d+)$", r"kind 0 \1 7777"),
                      (r"^flip 107 75$", "flip 107 75\nflip 107 107"),
                      (r"^out 0 N$", "out 0 C")]:
        assert check(_tamper(txt, pat, repl), tmp_path)[0] == 2, pat


def test_char_claim_needs_pcc2(tmp_path):
    L = sfa.any_string()
    stages = [("sft", _insert_sft())]
    P = _partition(L, stages)
    cs, ccs = _stages(P, stages)
    txt, _ = pcert.robust_certificate(P, pcert.cnfa_of(L, P), cs, ccs=ccs)
    assert check(txt.replace("PCC 2", "PCC 1", 1), tmp_path)[0] == 2
