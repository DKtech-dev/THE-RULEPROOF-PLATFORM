"""Exactness of the ArgFuscator closure (research extension).

The closure built by :mod:`ruleproof.argfuscator` from symbolic transducers is compared with an
independent *enumerative oracle*: a line-by-line transliteration of each modifier's
``GenerateOutput`` (ArgFuscator ``src/Modifiers/*.ts`` at the pinned commit) in which every
``CoinFlip`` and ``ChooseRandom`` is replaced by enumeration of all its outcomes. The comparison
is *language equality* decided by RuleProof's product engine, not sampling:

* modifiers with a finite closure (QuoteInsertion, OptionCharSubstitution, RandomCase): the
  closure equals the oracle's output set exactly;
* CharacterInsertion (infinite closure): the closure intersected with "at most K inserted
  characters" equals the oracle's output set with the do/while loop unrolled K times.
"""
import itertools
import random

import pytest

from ruleproof import argfuscator as af
from ruleproof import sfa
from ruleproof.charset import CharSet

VC, OC = "=:", "/-"


# --------------------------------------------------------------------- enumerative oracle
def o_character_insertion(content, included, chars, offset, forced, K):
    """CharacterInsertion.GenerateOutput, every CoinFlip/ChooseRandom enumerated, <= K added."""
    new = content[:offset]
    last = len(content) - 1 if (content[0] in OC and content[-1] in VC) else None
    body = content[offset:last]
    tail = content[last:] if last is not None else []
    eligible = included
    results = []
    lo = 1 if forced else 0

    def rec(i, acc, used):
        if i == len(body):
            results.append(tuple(acc + tail))
            return
        acc2 = acc + [body[i]]
        if not eligible:
            rec(i + 1, acc2, used)
            return
        for n in range(lo, K - used + 1):
            for ins in itertools.product(chars, repeat=n):
                rec(i + 1, acc2 + list(ins), used + n)
    rec(0, list(new), 0)
    return results


def o_quote_insertion(content, included):
    if not included:
        return [tuple(content)]
    s = "".join(content)
    per_part = []
    for part in s.split(" "):
        chars = list(part)
        outs = set()
        flags = []
        for idx, ch in enumerate(chars):
            nxt = chars[idx + 1] if idx + 1 < len(chars) else ""
            flags.append(_q_ok(ch) and (nxt == "" or _q_ok(nxt)))
        cand = [i for i, f in enumerate(flags) if f]
        for choice in itertools.product((0, 1), repeat=len(cand)):
            ins = {cand[j] for j, c in enumerate(choice) if c}
            result = []
            for idx, ch in enumerate(chars):
                result.append(ch)
                if idx in ins:
                    result.append('"')
            if result.count('"') % 2 != chars.count('"') % 2:
                k = len(result) - 1 - result[::-1].index('"')
                del result[k]
            outs.add("".join(result))
        per_part.append(sorted(outs))
    return [tuple(" ".join(p)) for p in itertools.product(*per_part)]


def _q_ok(ch):
    return len(ch) == 1 and (ch.isascii() and (ch.isalnum() or ch in "-/"))


def o_option_char(content, included, O):
    out = [tuple(content)]
    if included and content[0] in O and (len(content) == 1 or content[1] not in O):
        for x in O:                      # the filter never removes the current char (see module)
            out.append(tuple([x] + list(content[1:])))
    return out


def o_random_case(content, included):
    if not included:
        return [tuple(content)]
    opts = []
    for ch in content:
        low = "".join(sfa.js_tables()["lower"].get(ord(c), c) for c in ch)
        up = "".join(sfa.js_tables()["upper"].get(ord(c), c) for c in ch)
        opts.append((ch, up if low == ch else low))
    return [tuple(x) for x in itertools.product(*opts)]


def oracle(profile, command, K=1):
    tokens = af.tokenize(command, profile.args)
    states = {tuple(tuple(t.content) for t in tokens)}
    for name, p in profile.ordered():
        if name not in af.MODELLED:
            continue
        inc = set(p.get("AppliesTo", []))
        nxt = set()
        for st in states:
            per_tok = []
            for tok, content in zip(tokens, st):
                c = list(content)
                included = tok.type in inc
                if name == "CharacterInsertion":
                    per_tok.append(o_character_insertion(
                        c, included, "".join(p["Characters"]), af._offset(p),
                        af._probability(p) >= 1, K))
                elif name == "QuoteInsertion":
                    per_tok.append(o_quote_insertion(c, included))
                elif name == "OptionCharSubstitution":
                    per_tok.append(o_option_char(c, included, "".join(p["OutputOptionChars"])))
                elif name == "RandomCase":
                    per_tok.append(o_random_case(c, included))
            for combo in itertools.product(*per_tok):
                nxt.add(combo)
        states = nxt
        if name == "CharacterInsertion":
            # bound the *total* number of insertions (per-token bounds were K each)
            states = {st for st in states
                      if sum(len(t) for t in st) - sum(len(t.content) for t in tokens) <= K}
    outs = set()
    for st in states:
        outs.add(af.assemble(tokens, ["".join(t) for t in st]))
    outs.add(command)
    return outs


# --------------------------------------------------------------------- helpers
def trie(strings):
    m = sfa.SNFA()
    root = m.new()
    m.start = {root}
    kids = {}
    for s in strings:
        cur = root
        for ch in s:
            nxt = kids.get((cur, ch))
            if nxt is None:
                nxt = kids[(cur, ch)] = m.new()
                m.add(cur, CharSet.of(ch), nxt)
            cur = nxt
        m.final.add(cur)
    return m


def at_most_k(ins: CharSet, K: int):
    other = sfa.cs_minus(sfa.ANY, ins)
    parts = [sfa.star(sfa.charset_lang(other))]
    one = sfa.concat(sfa.charset_lang(ins), sfa.star(sfa.charset_lang(other)))
    for _ in range(K):
        parts.append(sfa.opt(one))
    return sfa.concat(*parts)


def assert_equal_lang(a, b):
    ok1, w1 = sfa.subset(a, b)
    ok2, w2 = sfa.subset(b, a)
    assert ok1 is True, f"closure has extra string {w1!r}"
    assert ok2 is True, f"closure misses oracle string {w2!r}"


def prof(mods, args=()):
    return af.ToolProfile("t", 0, list(mods), list(args))


ALL = ["command", "argument", "value", "path", "url"]


# --------------------------------------------------------------------- tokeniser unit tests
def test_tokenise_value_char_split_and_spacing():
    toks = af.tokenize("tool.exe /a:b -c=d e", [])
    assert [t.content for t in toks] == ["tool.exe", "/a:", "b", "-c=", "d", "e"]
    assert [t.type for t in toks] == ["command", "argument", "value", "argument", "value", "value"]
    assert af.assemble(toks, [t.content for t in toks]) == "tool.exe /a:b -c=d e"


def test_tokenise_quotes_and_paths():
    toks = af.tokenize('x "a b" c:\\w\\f.txt http://h/p 1.2.3.4 HKLM\\s', [])
    assert [t.content for t in toks] == ["x", '"a b"', "c:\\w\\f.txt", "http://h/p", "1.2.3.4", "HKLM\\s"]
    assert [t.type for t in toks] == ["command", "value", "path", "url", "url", "disabled"]


def test_tokenise_known_short_argument_split():
    args = [af.Arg(("-a",), 0), af.Arg(("-b",), 1)]
    assert [t.content for t in af.tokenize("t -ab", args)] == ["t", "-a", "-b"]
    assert [t.content for t in af.tokenize("t -bx", args)] == ["t", "-b", "x"]


def test_js_trim_differs_from_python_strip():
    assert [t.content for t in af.tokenize("\ufeffa b\u001c", [])] == ["a", "b\u001c"]


def test_unfaithful_tokenisation_is_out_of_domain():
    """The generator re-spells these commands before any modifier runs; its outputs are not
    validated equivalents, so they are outside the domain."""
    args = [af.Arg(("-c", "-command"), 1), af.Arg(("-a",), 0), af.Arg(("-b",), 0)]
    p = prof([FINITE_MODS[2]], args)
    for c in ["powershell -command x", "x /user: bob", "t -ab", "t -cx"]:
        assert not af.faithful(c, af.tokenize(c, args))
        with pytest.raises(af.OutOfDomain):
            p.closure(c)
    for c in ["t -a -b", "t  -c   x ", 't "a  b"', "t /user:bob", "t -c"]:
        assert af.faithful(c, af.tokenize(c, args))
        p.closure(c)


def test_artefact_is_out_of_domain():
    p = prof([("CharacterInsertion", {"AppliesTo": ["argument"], "Characters": ["\u00ad"],
                                      "Offset": "3", "Probability": "0.5"})])
    with pytest.raises(af.OutOfDomain):
        p.closure("t /a:")
    p.closure("t /ab:")          # length 4 > Offset: fine


# --------------------------------------------------------------------- exactness vs oracle
FINITE_MODS = [
    ("QuoteInsertion", {"AppliesTo": ["argument", "path", "url", "value"], "Probability": "0.5"}),
    ("OptionCharSubstitution", {"AppliesTo": ["argument", "value"], "OutputOptionChars": ["-", "/", "\u2013"], "Probability": "0.5"}),
    ("RandomCase", {"AppliesTo": ["command", "argument", "path", "value"], "Probability": "0.5"}),
]

COMMANDS = [
    "t /a", "T -Ab:c", 't "x"y', "t a1-/b", "t --x -", "t /a: b", 't a"b"c d', "t \u00dfa -k",
    "t -\u2013a", "t c:\\a.b", "t /a=1 -q", "t 'q r' s",
]


@pytest.mark.parametrize("cmd", COMMANDS)
@pytest.mark.parametrize("subset", [(0,), (1,), (2,), (0, 1), (1, 2), (0, 2), (0, 1, 2)])
def test_finite_modifiers_exact(cmd, subset):
    p = prof([FINITE_MODS[i] for i in subset])
    if not af.faithful(cmd, af.tokenize(cmd, p.args)):
        with pytest.raises(af.OutOfDomain):
            p.closure(cmd)
        return
    assert_equal_lang(p.closure(cmd), trie(oracle(p, cmd)))


@pytest.mark.parametrize("offset", [0, 1, 2, 3])
@pytest.mark.parametrize("prob", ["0.5", "1"])
@pytest.mark.parametrize("applies", [["argument"], ["argument", "value"], ["command"]])
@pytest.mark.parametrize("cmd", ["t /ab: c", "t -x=", "t /a:b", "t ab -c", "t -", "t /:x"])
def test_character_insertion_exact(offset, prob, applies, cmd):
    ins = ["\u00ad", "\u200b"]
    p = prof([("CharacterInsertion", {"AppliesTo": applies, "Characters": ins,
                                      "Offset": str(offset), "Probability": prob})])
    try:
        c = p.closure(cmd)
    except af.OutOfDomain:
        toks = af.tokenize(cmd, [])
        assert (any(af.insertion_artefact(t.content, offset) for t in toks)
                or not af.faithful(cmd, toks))
        return
    K = 2
    bounded = sfa.intersect(c, at_most_k(CharSet.of("".join(ins)), K))
    assert_equal_lang(bounded, trie(oracle(p, cmd, K=K)))


@pytest.mark.parametrize("seed", range(40))
def test_random_pipelines_exact(seed):
    rnd = random.Random(seed)
    alphabet = "aB/-:=\" x1"
    cmd = "t " + "".join(rnd.choice(alphabet) for _ in range(rnd.randint(2, 7)))
    mods = []
    if rnd.random() < 0.6:
        mods.append(("CharacterInsertion", {"AppliesTo": rnd.sample(ALL, 2), "Characters": ["^"],
                                            "Offset": str(rnd.randint(0, 2)),
                                            "Probability": rnd.choice(["0.5", "1"])}))
    for m in FINITE_MODS:
        if rnd.random() < 0.5:
            mods.append((m[0], dict(m[1], AppliesTo=rnd.sample(ALL, rnd.randint(1, 4)))))
    rnd.shuffle(mods)                          # model-file order must not matter
    p = prof(mods)
    try:
        c = p.closure(cmd)
    except af.OutOfDomain:
        return
    K = 2
    if any(n == "CharacterInsertion" for n, _ in mods):
        c = sfa.intersect(c, at_most_k(CharSet.of("^"), K))
    assert_equal_lang(c, trie(oracle(p, cmd, K=K)))


# --------------------------------------------------------------------- independent replay
import importlib.util as _ilu
import os as _os

_spec = _ilu.spec_from_file_location("af_replay", _os.path.join(
    _os.path.dirname(__file__), "..", "independent", "argfuscator-replay", "replay.py"))
replay = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(replay)


def _doc(p, cmd, x, trace):
    return {"command": cmd, "witness": x, "trace": trace,
            "model": {"modifiers": [[n, q] for n, q in p.modifiers],
                      "arguments": [[list(a.aliases), a.value_count, a.redundant] for a in p.args]}}


@pytest.mark.parametrize("seed", range(40))
def test_replay_confirms_every_oracle_output_and_refutes_tampering(seed):
    rnd = random.Random(1000 + seed)
    cmd = "t " + "".join(rnd.choice("aB/-:=\" x1") for _ in range(rnd.randint(2, 6)))
    mods = [("CharacterInsertion", {"AppliesTo": rnd.sample(ALL, 2), "Characters": ["^"],
                                    "Offset": str(rnd.randint(0, 2)),
                                    "Probability": rnd.choice(["0.5", "1"])})]
    for m in FINITE_MODS:
        if rnd.random() < 0.7:
            mods.append((m[0], dict(m[1], AppliesTo=rnd.sample(ALL, rnd.randint(1, 4)))))
    p = prof(mods)
    try:
        p.closure(cmd)
    except af.OutOfDomain:
        return
    outs = sorted(oracle(p, cmd, K=1))
    for x in outs[:60]:
        tr = p.explain(cmd, x)
        assert tr is not None, x
        ok, why = replay.check(_doc(p, cmd, x, tr))
        assert ok, (x, why, tr)
    # tampering: a witness the trace does not spell, and a step the modifier cannot take
    x = outs[-1]
    tr = p.explain(cmd, x)
    assert not replay.check(_doc(p, cmd, x + "Z", tr))[0]
    if not tr.get("identity"):
        for t in tr["tokens"]:
            if t["steps"]:
                name, before, after = t["steps"][-1]
                t["steps"][-1] = [name, before, after + "☃"]
                t["output"] = after + "☃"
                assert not replay.check(_doc(p, cmd, x, tr))[0]
                break


@pytest.mark.parametrize("word", ["ab", "a-b", '"a', 'a"b"', "-x:", "/ab=", "a b", "ß-", "x/y", "-", '""'])
def test_replay_steps_agree_with_enumeration(word):
    """Each replay membership function accepts exactly the enumerated GenerateOutput outputs
    (within a universe that contains every candidate output)."""
    w = list(word)
    ins = {"Characters": ["^"], "Offset": "1", "Probability": "0.5"}
    universe = set()
    for n in range(len(word) + 3):
        for t in itertools.product(set(word) | {'"', "^", "-", "/", "B", "S"}, repeat=n):
            universe.add("".join(t))
    for name, gen, chk in [
        ("QuoteInsertion", lambda: o_quote_insertion(w, True), lambda a: replay.can_quote(word, a)),
        ("RandomCase", lambda: o_random_case(w, True), lambda a: replay.can_case(word, a)),
        ("OptionCharSubstitution", lambda: o_option_char(w, True, "-/"),
         lambda a: replay.can_option(word, a, {"OutputOptionChars": ["-", "/"]})),
        ("CharacterInsertion", lambda: o_character_insertion(w, True, "^", 1, False, 2),
         lambda a: replay.can_insert(word, a, ins) and a.count("^") - word.count("^") <= 2),
    ]:
        if name == "CharacterInsertion" and word[:1] in OC and word[-1:] in VC and len(word) <= 1:
            continue
        expected = {"".join(o) for o in gen()} & universe
        got = {a for a in universe if chk(a)}
        assert got == expected, (name, word, sorted(got ^ expected)[:5])
