"""Portable regex translation (RULEPROOF INFINITY, gate G17)."""
import re

import pytest

from ruleproof import portable_regex as PR

BS = chr(92)                      # backslash; escapes are built from parts on purpose
U = BS + "u"


def esc(cp):
    return f"{U}{cp:04x}"


def test_escapes_and_padding():
    p = r"\A[\s\S]*[Ss" + esc(0x17F) + "]" + esc(0x2D) + r"\x41[\s\S]*\Z"
    q = PR.translate(p)
    assert "\\u" not in q and "\\A" not in q and "\\Z" not in q
    assert PR.validate(p, q) == (True, None)


def test_shorthands_expand_to_ruleproof_ascii_sets():
    for p in [r"a\sb", r"[\w-]+x", r"\d{2}", r"[^\s]z", r"q\S"]:
        q = PR.translate(p)
        assert not re.search(r"\\[sSdDwW]", q)
        assert PR.validate(p, q) == (True, None)
        # Python re.ASCII is RuleProof's reference dialect: translations agree on samples
        for s in ["a b", "a b", "a\vb", "x-x", "12", "٣٤", "qZ", "q ", " z"]:
            assert (re.search(p, s, re.ASCII) is None) == (re.search(q, s) is None), (p, s)


def test_end_anchor_needs_trimmed_domain():
    p = r"ab\Z"
    with pytest.raises(PR.NotPortable):
        PR.translate(p)
    q = PR.translate(p, dollar=True)
    ok, w = PR.validate(p, q)
    assert ok is False and w.endswith("\n")          # differs only before a final newline
    assert PR.validate(p, q, domain="trimmed") == (True, None)


def test_validation_rejects_a_wrong_translation():
    ok, w = PR.validate(r"a\sb", "a b")
    assert ok is False and w is not None


@pytest.mark.parametrize("engine", ["re2", "pcre2"])
def test_translations_compile_in_backend_engines(engine):
    mod = pytest.importorskip(engine)
    for p in [r"\A[\s\S]*[Ss" + esc(0x17F) + r"]" + esc(0x2D) + r"[\s\S]*\Z", r"a\sb", r"[^\s]z",
              "x" + esc(0xDF) + esc(0x130)]:
        q = PR.translate(p)
        c = mod.compile(q)
        for s in ["a b", "a\vb", " z", "xßİ", "s-", "S-"]:
            got = c.search(s)
            assert (got is not None and got is not False) == (re.search(p, s, re.ASCII) is not None), (p, s)


def test_translate_rule_document():
    doc = {"detection": {"sel": {"CommandLine|re": r"\A[\s\S]*a" + esc(0x2D) + r"b[\s\S]*\Z",
                                 "Image|endswith": "\\x.exe"},
                         "condition": "sel"}}
    nd, outcomes, doms = PR.translate_rule(doc)
    assert outcomes == ["validated_all_domain"] and doms == ["all"]
    assert nd["detection"]["sel"]["CommandLine|re"] == r"a\-b"
    assert nd["detection"]["sel"]["Image|endswith"] == "\\x.exe"
    bad = {"detection": {"sel": {"CommandLine|re": r"a\bb"}, "condition": "sel"}}
    assert PR.translate_rule(bad)[0] is None


def test_r3_engine_divergent_syntax_is_not_portable():
    """Internal review R3-1: validate compares RuleProof's readings of p and q, so syntax passed
    through unchanged must be syntax every engine reads like RuleProof. Each of these was
    'validated' by an earlier version although RE2 or PCRE2 reads it differently."""
    import pytest
    from ruleproof import portable_regex as pr
    BS = chr(92)
    for p in ["abc$", "a" + BS + "vb", "(?i)k", "(?a)" + BS + "w", "x{,2}y", "a{,}",
              "x{1, 2}y", "x{ 1}", BS + "xZZ", "a" + BS + "1", "a" + BS + "0"]:
        with pytest.raises(pr.NotPortable):
            pr.translate(p)


def test_r3_whitelisted_syntax_still_translates():
    from ruleproof import portable_regex as pr
    BS = chr(92)
    for p, q in [("(?:ab){1,2}c", "(?:ab){1,2}c"), ("a" + BS + "tb", "a" + BS + "x09b"),
                 ("x{3}|y{2,}", "x{3}|y{2,}")]:
        assert pr.translate(p) == q
        assert pr.validate(p, q) == (True, None)


def test_r4_posix_bracket_syntax_is_escaped_in_classes():
    """Engine fuzz (seeds 2-4): '[..]', '[.\\-.]' and similar class bodies were passed through
    unchanged; PCRE2 reads '[.' ... '.]' as a POSIX collating element and refuses to compile.
    Inside a class '[', '.', ':', '=', '&', '~', '|' are now escaped."""
    from ruleproof import portable_regex as pr
    BS = chr(92)
    for p in ["[..][S-Z]?", "[.a.]", "[:a:]x", "[=a=]", "[a&&b]", "[x~~y]", "[a||b]"]:
        q = pr.translate(p)
        assert pr.validate(p, q) == (True, None)
        body = q[q.index("[") + 1:q.index("]", q.index("[") + 2)]
        for ch in "[.:=&~|":
            assert ch not in body.replace(BS + ch, ""), (p, q)


def test_translations_agree_with_independent_engines():
    """Independent oracle (no RuleProof parser): Python re.ASCII on the original versus RE2 and
    PCRE2 on the translation, on boundary-rich strings, for a seeded sample of fuzzed regexes.
    Runs only where google-re2 and pcre2 are installed (the E4 venv)."""
    import importlib.util
    import os
    import sys
    pytest = __import__("pytest")
    if importlib.util.find_spec("re2") is None or importlib.util.find_spec("pcre2") is None:
        pytest.skip("google-re2 / pcre2 not installed")
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "experiments", "infinity"))
    import fuzz_translator_engines as F
    import json
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        F.main(["--trials", "150", "--strings", "30", "--seed", "7", "--out", d])
        res = json.load(open(os.path.join(d, "fuzz_translator_engines_seed7.json")))
    assert res["counts"].get("DISAGREEMENT", 0) == 0, res["failures"][:3]
    assert res["counts"].get("validate=True", 0) > 50
