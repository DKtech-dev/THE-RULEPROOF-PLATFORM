"""Unit tests for the independent binder. Expected values come from the specification texts
(docs/concepts/semantics.md, the Coq models Glob.v / CaseFold.v / Kleene.v, the Sigma
specification, Python's re documentation for the regex dialect, ECMA-262 for `trim`), never
from RuleProof's producer.

Run: python3 -m pytest independent/binder/tests   (or python3 -m unittest discover)"""

import os
import random
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import yaml  # noqa: E402

import binder  # noqa: E402
from binder import Rule, Unsupported, regex_search_nfa, domain_charsets, domain_dfa  # noqa: E402
from fa import Partition, NFA, determinize, ANY, shortest_accepted  # noqa: E402
import run_binder  # noqa: E402


def rule(det, cond="sel"):
    d = {"detection": dict(det)}
    d["detection"]["condition"] = cond
    return Rule(d)


def lang(r, cube=None, extra=()):
    """Return a membership function w -> bool of the binder DFA for cube."""
    sets = r.charsets() | domain_charsets() | set(extra)
    part = Partition(sets)
    dfas = r.compile(part)
    T, F = r.kleene(cube or {}, dfas, part.size)

    def mem(w):
        q = T.start
        for ch in w:
            q = T.trans[q][part.sym_of_cp(ord(ch))]
        return T.accept[q]
    return mem, T, F, part


class Wildcards(unittest.TestCase):
    def test_star_question(self):
        m = lang(rule({"sel": {"CommandLine": "a*b?c"}}))[0]
        self.assertTrue(m("abxc"))
        self.assertTrue(m("aZZZbxc"))
        self.assertFalse(m("abc"))          # '?' needs exactly one code point
        self.assertTrue(m("ab\U0001F600c"))  # one astral code point is one character
        self.assertFalse(m("xabxc"))        # whole-value match

    def test_escapes(self):
        m = lang(rule({"sel": {"CommandLine": r"a\*b\?c\\d\x"}}))[0]
        self.assertTrue(m("a*b?c\\d\\x"))   # \x: backslash before other char is literal
        self.assertFalse(m("aXb?c\\d\\x"))
        m = lang(rule({"sel": {"CommandLine": "ab\\"}}))[0]   # trailing backslash literal
        self.assertTrue(m("ab\\"))
        m = lang(rule({"sel": {"CommandLine": r"a\\*"}}))[0]   # \\ then a real wildcard
        self.assertTrue(m("a\\zzz"))
        self.assertFalse(m("a*"))

    def test_modifiers(self):
        m = lang(rule({"sel": {"CommandLine|contains": "abc"}}))[0]
        self.assertTrue(m("xxabcyy"))
        self.assertFalse(m("ab"))
        m = lang(rule({"sel": {"CommandLine|startswith": "abc"}}))[0]
        self.assertTrue(m("abcz"))
        self.assertFalse(m("zabc"))
        m = lang(rule({"sel": {"CommandLine|endswith": "abc"}}))[0]
        self.assertTrue(m("zabc"))
        self.assertFalse(m("abcz"))

    def test_list_or_and_all(self):
        m = lang(rule({"sel": {"CommandLine|contains": ["a1", "b2"]}}))[0]
        self.assertTrue(m("xa1"))
        self.assertTrue(m("b2"))
        self.assertFalse(m("a2b1"))
        m = lang(rule({"sel": {"CommandLine|contains|all": ["a1", "b2"]}}))[0]
        self.assertFalse(m("xa1"))
        self.assertTrue(m("b2--a1"))


class CaseFolding(unittest.TestCase):
    def test_fold_function(self):
        # semantics.md: single-code-point casefold(), else lower(), else itself
        self.assertEqual(binder.fold_cp(ord("A")), ord("a"))
        self.assertEqual(binder.fold_cp(0x212A), ord("k"))      # KELVIN SIGN casefolds to k
        self.assertEqual(binder.fold_cp(0x17F), ord("s"))       # LONG S casefolds to s
        self.assertEqual(binder.fold_cp(0xDF), 0xDF)            # ß casefolds to 'ss' (2), lower ß
        self.assertEqual(binder.fold_cp(0x130), 0x130)          # İ: casefold 2 cps, lower 2 cps
        self.assertEqual(binder.fold_cp(0x1E9E), 0xDF)          # ẞ casefold 'ss', lower ß

    def test_default_insensitive(self):
        m = lang(rule({"sel": {"CommandLine": "kiss"}}))[0]
        self.assertTrue(m("KISS"))
        self.assertTrue(m("\u212Ai\u017Fs"))      # Kelvin sign, long s
        self.assertFalse(m("kis"))
        m = lang(rule({"sel": {"CommandLine": "stra\u00dfe"}}))[0]
        self.assertTrue(m("STRA\u1E9EE"))          # capital sharp s folds to ß (single cp)
        self.assertFalse(m("STRASSE"))             # no multi-character expansion

    def test_cased(self):
        m = lang(rule({"sel": {"CommandLine|cased": "Ab"}}))[0]
        self.assertTrue(m("Ab"))
        self.assertFalse(m("ab"))


class Windash(unittest.TestCase):
    def test_positions(self):
        m = lang(rule({"sel": {"CommandLine|windash|contains": " -foo"}}))[0]
        for d in ("-", "/", "\u2013", "\u2014", "\u2015"):
            self.assertTrue(m("x " + d + "foo"))
        self.assertFalse(m("x +foo"))
        # a dash inside a word (a-b) is not at a \B[-/]\b position: not expanded
        m = lang(rule({"sel": {"CommandLine|windash": "a-b"}}))[0]
        self.assertTrue(m("a-b"))
        self.assertFalse(m("a/b"))
        # value start counts as non-word context
        m = lang(rule({"sel": {"CommandLine|windash": "/c"}}))[0]
        self.assertTrue(m("-c"))
        self.assertTrue(m("\u2015C"))

    def test_more_than_three(self):
        with self.assertRaises(Unsupported):
            rule({"sel": {"CommandLine|windash": "-a -b -c -d"}})


class Base64Offset(unittest.TestCase):
    def test_fragments(self):
        import base64
        r = rule({"sel": {"CommandLine|base64offset|contains": "http"}})
        m = lang(r)[0]
        for pre in (b"", b"x", b"xy"):
            enc = base64.b64encode(pre + b"http://a").decode()
            self.assertTrue(m(enc), enc)
        self.assertFalse(m(base64.b64encode(b"htxp").decode()))


class Regex(unittest.TestCase):
    PATTERNS = ["a.c", "^ab", "ab$", r"ab\Z", r"\Aab", r"\d+x", r"\s", r"\w\W", "[^a-c]x",
                "(ab|cd)*e", "a{2,3}", "a{2,}b", "x?y+?", "(?i)ab", "[a-c]{1,2}$", "^$",
                "a$\n", "(?s)a.b", "[\\s\\d]q", "(?:a|^b)c", "a|", "(a|b$)c?", "[^\\w]"]
    ALPHA = ["a", "b", "c", "d", "e", "x", "y", "q", "A", "B", "1", " ", "\n", "\x0b", "\x1c",
             "\u00e9", "\u212a", "_", "-"]

    def test_against_python_re(self):
        rnd = random.Random(1)
        for p in self.PATTERNS:
            for ic in (False, True):
                n = regex_search_nfa(p, ic, False)
                part = Partition(n.labels())
                d = determinize(n, part)
                fl = re.ASCII | (re.I if ic else 0)
                for _ in range(400):
                    w = "".join(rnd.choice(self.ALPHA) for _ in range(rnd.randint(0, 5)))
                    q = d.start
                    for ch in w:
                        q = d.trans[q][part.sym_of_cp(ord(ch))]
                    self.assertEqual(d.accept[q], re.search(p, w, fl) is not None,
                                     (p, ic, repr(w)))

    def test_ascii_classes(self):
        # semantics.md: ASCII character classes and ASCII regex case matching
        r = rule({"sel": {"CommandLine|re": r"^\s\d\w$"}})
        m = lang(r)[0]
        self.assertTrue(m(" 1a"))
        self.assertFalse(m("\u00a01a"))     # NBSP is not ASCII \s
        self.assertFalse(m(" \u0661a"))     # ARABIC-INDIC ONE is not ASCII \d
        r = rule({"sel": {"CommandLine|re|i": "k"}})
        m = lang(r)[0]
        self.assertTrue(m("K"))
        self.assertFalse(m("\u212a"))       # no Unicode case matching under re.ASCII

    def test_unsupported(self):
        for p in [r"\bfoo", r"(a)\1", "(?=a)", "(?#c)a", "(?>a)", "a++", "(?m)^a"]:
            with self.assertRaises(Unsupported, msg=p):
                regex_search_nfa(p)
        with self.assertRaises(Unsupported):
            rule({"sel": {"CommandLine|re|m": "a"}})


class Conditions(unittest.TestCase):
    DET = {"s1": {"CommandLine|contains": "a"}, "s2": {"CommandLine|contains": "b"},
           "_u": {"CommandLine|contains": "c"}, "f": {"CommandLine|contains": "z"}}

    def check(self, cond, table):
        m = lang(rule(self.DET, cond))[0]
        for w, exp in table.items():
            self.assertEqual(m(w), exp, (cond, w))

    def test_ops(self):
        self.check("s1 and not s2", {"a": True, "ab": False, "b": False})
        self.check("s1 or s2 and f", {"a": True, "bz": True, "b": False})   # and binds tighter
        self.check("(s1 or s2) and f", {"a": False, "az": True})
        self.check("not not s1", {"a": True, "b": False})
        self.check("1 of s*", {"a": True, "b": True, "c": False})
        self.check("all of s*", {"ab": True, "a": False})
        self.check("1 of them", {"c": False, "z": True})          # _u omitted by them
        self.check("all of them", {"abz": True, "abcz": True, "ab": False})
        self.check("any of _*", {"c": True, "a": False})          # pattern with leading _

    def test_condition_list(self):
        m = lang(rule(self.DET, ["s1", "s2"]))[0]
        self.assertTrue(m("b"))

    def test_unsupported(self):
        for c in ["2 of s*", "s1 AND s2", "s1 | count() > 2", "nosuch"]:
            with self.assertRaises(Unsupported, msg=c):
                rule(self.DET, c)


class Atoms(unittest.TestCase):
    def test_other_fields_and_cubes(self):
        det = {"sel": {"Image|endswith": ["\\a.exe", "\\b.exe"]},
               "f": {"Image|endswith": "\\a.exe", "CommandLine": "x"}}
        r = rule(det, "sel and not f")
        ta, tb = "Image|endswith: '\\\\a.exe'", "Image|endswith: '\\\\b.exe'"
        self.assertEqual(set(r.other_atoms), {ta, tb})
        m = lang(r, {ta: True})[0]
        self.assertFalse(m("x"))
        self.assertTrue(m("y"))
        # cube {b: True} leaves a free: rule is undetermined on "x"
        mem, T, F, part = lang(r, {tb: True})
        self.assertFalse(mem("x"))
        # undetermined region non-empty
        from fa import complement, d_and
        U = d_and(complement(T), complement(F))
        self.assertIsNotNone(shortest_accepted([U], lambda a: a[0], part.size))

    def test_null_exists(self):
        m = lang(rule({"sel": {"CommandLine": None}}))[0]
        self.assertFalse(m("x"))
        m = lang(rule({"sel": {"CommandLine|exists": True}}))[0]
        self.assertTrue(m(""))
        m = lang(rule({"sel": {"CommandLine|exists": False}}))[0]
        self.assertFalse(m("x"))

    def test_keywords_unsupported(self):
        with self.assertRaises(Unsupported):
            rule({"sel": ["foo", "bar"]})

    def test_atom_text(self):
        d = yaml.safe_load("detection:\n  s:\n    OriginalFileName: 'AddInUtil.exe'\n"
                           "  condition: s\n")
        self.assertIn("OriginalFileName: 'AddInUtil.exe'", Rule(d).other_atoms)


class Domain(unittest.TestCase):
    def test_trimmed(self):
        part = Partition(domain_charsets())
        D = domain_dfa(part, "trimmed")

        def mem(w):
            q = D.start
            for ch in w:
                q = D.trans[q][part.sym_of_cp(ord(ch))]
            return D.accept[q]
        self.assertFalse(mem(""))
        self.assertTrue(mem("a b"))
        self.assertFalse(mem(" a"))
        self.assertFalse(mem("a\u3000"))       # ideographic space (Zs) is trimmed by JS
        self.assertFalse(mem("a\ufeff"))       # BOM is JS whitespace
        self.assertTrue(mem("a\u200b"))        # ZWSP is not
        self.assertFalse(mem("a\ud800b"))      # surrogate: outside BMP domain
        self.assertFalse(mem("a\U0001F600"))   # astral


class CertComparison(unittest.TestCase):
    """compare_with_cert against hand-made certificates."""

    def make(self, tmp, nfa_lines, table):
        body = ["PCC 2", f"classes {len(set(k for _l, _h, k in table))}"]
        body += [f"class {k} {lo} {hi}" for lo, hi, k in table]
        body += ["nfa A"] + nfa_lines + ["end", "claim robust_c A - INV"]
        p = os.path.join(tmp, "c.pcc")
        with open(p, "w") as fh:
            fh.write("\n".join(body) + "\n")
        return p

    def test_equal_and_mismatch(self):
        import tempfile
        from certread import read_cert
        # classes: 0 = 'a'/'A', 1 = everything else
        table = [(0, 64, 1), (65, 65, 0), (66, 96, 1), (97, 97, 0), (98, 0x10FFFF, 1)]
        with tempfile.TemporaryDirectory() as tmp:
            rp = os.path.join(tmp, "r.yml")
            with open(rp, "w") as fh:
                fh.write("detection:\n  sel:\n    CommandLine|contains: 'a'\n  condition: sel\n")
            ctx = run_binder.RuleCtx(rp)
            L, _ = ctx.cube_language({}, "trimmed")
            good = self.make(tmp, ["i 0", "f 1", "e 0 0-1 0", "e 0 0-0 1", "e 1 0-1 1"], table)
            dom, full, _n, _s = run_binder.compare_with_cert(ctx, L, read_cert(good), "trimmed")
            self.assertIsNone(dom)
            self.assertIsNone(full)
            # a certificate that accepts only words starting with class 0
            bad = self.make(tmp, ["i 0", "f 1", "e 0 0-0 1", "e 1 0-1 1"], table)
            dom, full, _n, _s = run_binder.compare_with_cert(ctx, L, read_cert(bad), "trimmed")
            self.assertEqual(dom[0], [0, 65])       # shortest: U+0000 then 'A' (least reps; NUL is not JS whitespace)
            self.assertTrue(dom[1])
            self.assertFalse(dom[2])
            # a class table that merges 'a' with KELVIN SIGN breaks equality at char level
            table2 = [(0, 64, 1), (65, 65, 0), (66, 96, 1), (97, 97, 0), (98, 8489, 1),
                      (8490, 8490, 0), (8491, 0x10FFFF, 1)]
            c3 = self.make(tmp, ["i 0", "f 1", "e 0 0-1 0", "e 0 0-0 1", "e 1 0-1 1"], table2)
            dom, _f, _n, _s = run_binder.compare_with_cert(ctx, L, read_cert(c3), "trimmed")
            self.assertEqual(dom[0], [8490])


if __name__ == "__main__":
    unittest.main()


class Minimisation(unittest.TestCase):
    def test_hopcroft_vs_moore(self):
        from fa import DFA, minimize, minimize_moore
        rnd = random.Random(7)
        for _ in range(300):
            n, k = rnd.randint(1, 12), rnd.randint(1, 3)
            d = DFA(k, [[rnd.randrange(n) for _ in range(k)] for _ in range(n)],
                    [rnd.random() < 0.4 for _ in range(n)])
            m = minimize(d)
            self.assertEqual(m.n, minimize_moore(d))
            # same language on all words up to length 5
            for L in range(6):
                for _t in range(10):
                    w = [rnd.randrange(k) for _ in range(L)]
                    q1, q2 = d.start, m.start
                    for a in w:
                        q1, q2 = d.trans[q1][a], m.trans[q2][a]
                    self.assertEqual(d.accept[q1], m.accept[q2])
