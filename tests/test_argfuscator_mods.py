"""ArgFuscator's Regex, ReorderArgs, Shorthands and UrlTransformer: transducers against oracles.

* Regex statements and IpToHex's match are checked against V8 itself
  (``scripts/js_regex_oracle.js``, JavaScript built-ins only; skipped without node).
* UrlTransformer's rewrites are checked against a transliteration of ``GenerateOutput`` with
  explicit left-to-right matchers and the do/while loop bounded by ``K`` iterations.
* Shorthands and ReorderArgs are checked against a transliteration of their constructors and
  ``GenerateOutput`` (:mod:`ruleproof.argfuscator_mods`) and against the independent replay.
"""
import importlib.util
import itertools
import json
import os
import random
import shutil
import subprocess

import pytest

from ruleproof import argfuscator as af, argfuscator_mods as mods, sfa

HERE = os.path.dirname(os.path.abspath(__file__))
ORACLE = os.path.join(HERE, "..", "scripts", "js_regex_oracle.js")
NODE = shutil.which("node")
_spec = importlib.util.spec_from_file_location(
    "af_replay_mods", os.path.join(HERE, "..", "independent", "argfuscator-replay", "replay.py"))
replay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(replay)

K = 2
LT = af.LINE_TERMINATORS


def v8(items):
    res = subprocess.run([NODE, ORACLE], input=json.dumps(items), capture_output=True,
                         text=True, encoding="utf-8", check=True)
    return json.loads(res.stdout)


def outputs(T, s, limit=5000, max_len=80):
    return set(sfa.enumerate_strings(sfa.image(sfa.literal(s), T), limit=limit, max_len=max_len))


# ------------------------------------------------------------------------------- Regex
SPECIAL = "aAcCmMsSiIgG09_:/\\-\".x \u017f\u0131\u212a\u0130\u00e9" + LT


def regex_inputs(seed, n=250):
    rnd = random.Random(seed)
    out = set()
    alpha = "acmsi:/-\".0_x"
    for L in range(0, 4):
        for t in itertools.product(alpha, repeat=L):
            out.add("".join(t))
    for _ in range(n):
        out.add("".join(rnd.choice(SPECIAL) for _ in range(rnd.randint(0, 8))))
    out |= {"a.msi", "x.MSI\"", "/abc", "-Zz", "123", "C:\\x", "ab::", "::", "\u017fa", "\u212ac"}
    return sorted(out)


@pytest.mark.skipif(NODE is None, reason="node not installed")
@pytest.mark.parametrize("key", sorted(mods.REGEX_STATEMENTS))
@pytest.mark.parametrize("ci", [True, False])
@pytest.mark.parametrize("forced", [False, True])
def test_regex_statement_against_v8(key, ci, forced):
    src, rep = key
    T = mods.sft_regex({"RegexMatch": src, "RegexReplace": rep, "CaseSensitive": not ci}, forced)
    ins = regex_inputs(hash(key) & 0xFFFF)
    res = v8([["replace", src, "i" if ci else "", rep, s] for s in ins])
    for s, (matched, replaced) in zip(ins, res):
        want = {replaced} if matched else {s}
        if not forced:
            want.add(s)
        assert outputs(T, s) == want, (key, ci, forced, s)


# ----------------------------------------------------------------------------- IpToHex
def ip_inputs(seed, n=300):
    rnd = random.Random(seed)
    alpha = "0123456789.a:/\n"
    out = {"1.2.3.4", "http://10.0.0.1/x", "999.999.999.999", "1a2b3c4", "1234567", "1.2.3",
           "12.34.56.789.1", "0.0.0.0", "a1.2.3.4b", "1.2.3.4.5.6.7.8", "01.002.3.4",
           "1\u20282.3.4", "1\U0001F600.2.3.4", "\U0001F6001.2.3.4"}
    for _ in range(n):
        out.add("".join(rnd.choice(alpha) for _ in range(rnd.randint(0, 14))))
    return sorted(out)


def _cp_index(s, unit_index):
    u = 0
    for i, ch in enumerate(s):
        if u == unit_index:
            return i
        u += 2 if ord(ch) > 0xFFFF else 1
    return len(s)


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_ip_match_and_numbers_against_v8():
    ins = ip_inputs(5)
    res = v8([["ipmatch", s] for s in ins])
    vals = []
    for s, r in zip(ins, res):
        mo = mods._ip_re().search(s)
        if r is None:
            assert mo is None, s
            continue
        assert mo is not None and (mo.start(), mo.group()) == (_cp_index(s, r[0]), r[1]), s
        v = mods.ip_value(mo.group())
        if v is not None:
            vals.append(v)
    vals += [0, 255, mods.IP_MAX, 16843009]
    for v, (d, h) in zip(vals, v8([["tostring", v] for v in vals])):
        assert (str(v), format(v, "x")) == (d, h)


@pytest.mark.parametrize("forced", [False, True])
def test_ip_word_image_and_preimage_are_inverse(forced):
    T = mods.sft_ip_to_hex(forced)
    rnd = random.Random(11)
    for w in ip_inputs(7, 120):
        img = T.word_image(w)
        outs = set(sfa.enumerate_strings(img, limit=10))
        want = set(mods.ip_outputs(w)) if mods._ip_re().search(w) else {w}
        if not forced:
            want.add(w)
        assert outs == want, w
        for x in outs:
            assert T.word_preimage(x).accepts(w), (w, x)
            # the over-approximating transducer contains the exact relation
            assert sfa.image(sfa.literal(w), T).accepts(x), (w, x)
        # every sampled preimage word really maps to x
        for x in outs:
            P = T.word_preimage(x)
            for _ in range(5):
                y = sfa.random_word(P, rnd, max_len=40)
                if y is not None:
                    assert x in set(sfa.enumerate_strings(T.word_image(y), limit=10)), (x, y)


def test_ip_known_values():
    assert mods.ip_outputs("http://127.0.0.1/a") == ["http://2130706433/a", "http://0x7f000001/a"]
    assert mods.ip_outputs("1a2b3c4") == ["NaN", "0xNaN"]
    assert mods.ip_outputs("x") == ["x"]


# ------------------------------------------------------------------------ UrlTransformer
def url_window_matches(s):
    """/([^/])([/])([^/])/g on UTF-16 code units, reported as code-point spans (a, b) of the
    slash only, with whether the match consumed an astral c's high surrogate."""
    units = []
    for i, ch in enumerate(s):
        if ord(ch) > 0xFFFF:
            units += [(i, "h"), (i, "l")]
        else:
            units.append((i, ch))
    out, k = [], 0
    while k + 3 <= len(units):
        a, b, c = units[k][1], units[k + 1][1], units[k + 2][1]
        if a != "/" and b == "/" and c != "/":
            out.append(units[k + 1][0])
            k += 3
        else:
            k += 1
    return out


def url_traversal(s, p):
    opts = [kw + "/../" for kw in mods.URL_KEYWORDS]
    ms = url_window_matches(s)
    per = []
    for i in ms:
        reps = {"/" + "".join(seq) for n in range(1, K + 1) for seq in itertools.product(opts, repeat=n)}
        per.append(sorted(reps | ({"/"} if p < 1 else set())))
    res = set()
    for ch in itertools.product(*per):
        out, last = [], 0
        for i, x in zip(ms, ch):
            out.append(s[last:i])
            out.append(x)
            last = i + 1
        out.append(s[last:])
        res.add("".join(out))
    return res


def url_double(s, p):
    i = s.find("://")
    if i < 0:
        return {s}
    r = s[:i] + ":/" + s[i + 3:]
    return {r} if p >= 1 else {s, r}


def url_substitute(s, p):
    runs, i = [], 0
    while i < len(s):
        if s[i] == "/":
            j = i
            while j < len(s) and s[j] == "/":
                j += 1
            runs.append((i, j))
            i = j
        else:
            i += 1
    res = set()
    for ch in itertools.product(*[([0] if p >= 1 else [0, 1]) for _ in runs]):
        t = list(s)
        for (a, b), keep in zip(runs, ch):
            if not keep:
                t[a:b] = ["\\"] * (b - a)
        res.add("".join(t))
    return res


def url_inputs(seed, n=60, maxlen=8):
    rnd = random.Random(seed)
    alpha = "ab/:\\.1"
    out = {"http://a/b/c", "a//b", "/a/", "x/\U0001F600/y", "://", "a:/b://c://d", ""}
    for _ in range(n):
        out.add("".join(rnd.choice(alpha) for _ in range(rnd.randint(0, maxlen))))
    return sorted(out)


def _bounded(T, s, k):
    """Outputs of the traversal transducer with at most k segments per match (the oracle's bound)."""
    return {x for x in outputs(T, s, limit=200000, max_len=len(s) + 9 * 2 * 4 + 8)
            if all(x.count(kw + "/../") <= k * 4 for kw in mods.URL_KEYWORDS)}


@pytest.mark.parametrize("p", [0.5, 1.0])
def test_url_rewrites_against_oracle(p):
    forced = p >= 1
    D = mods.sft_leave_out_double_slashes(forced)
    S = mods.sft_url_substitute_slashes(forced)
    T = mods.sft_url_traversal(forced)
    for s in url_inputs(3):
        assert outputs(D, s) == url_double(s, p), s
        assert outputs(S, s) == url_substitute(s, p), s
        if len(url_window_matches(s)) <= 2:
            got = sfa.image(sfa.literal(s), T)
            for x in url_traversal(s, p):
                assert got.accepts(x), (s, x)
            # nothing else: every output, with its segments removed, is the input
            for x in sfa.enumerate_strings(got, limit=3000, max_len=len(s) + 40):
                y = x
                for kw in mods.URL_KEYWORDS:
                    y = y.replace(kw + "/../", "")
                assert y == s, (s, x)
                assert x in url_traversal_unbounded_check(s, x, p), (s, x)


def url_traversal_unbounded_check(s, x, p):
    """{x} if x is a traversal output of s with any number of segments, else set()."""
    ms = url_window_matches(s)
    pos, _i, last = 0, 0, 0
    for m in ms:
        pre = s[last:m + 1]
        if not x.startswith(pre, pos):
            return set()
        pos += len(pre)
        n = 0
        while True:
            hit = next((kw for kw in mods.URL_KEYWORDS if x.startswith(kw + "/../", pos)), None)
            if hit is None:
                break
            pos += len(hit) + 4
            n += 1
        if n == 0 and p >= 1:
            return set()
        last = m + 1
    return {x} if x[pos:] == s[last:] else set()


# ------------------------------------------------------------------- Shorthands, ReorderArgs
def _args(spec):
    return [af.Arg(tuple(a), vc) for a, vc in spec]


ARGS = _args([(["/user", "-u"], 1), (["/savecred"], 0), (["/smartcard"], 0), (["/noprofile"], 0),
              (["/env"], 0), (["/netonly"], 0), (["/profile"], 0), (["/trustlevel"], 0),
              (["/showtrustlevels"], 0), (["-Command", "-c", "-cmd"], 1), (["/x::"], 0)])


def shorthand_inputs(subs, seed):
    rnd = random.Random(seed)
    out = set()
    for k in list(subs)[:40]:
        for o in ["", "/", "-", "\u2013"]:
            for s in ["", ":", "=", "::"]:
                y = "".join(c.upper() if rnd.random() < 0.5 else c for c in k)
                out.add(o + y + s)
                out.add(o + k.replace("k", "\u212a") + s)
    out |= {"/USER:", "/u", "/sa", "/s", "x", "/", "", "-c", "-Command", "/X::"}
    return sorted(out)


@pytest.mark.parametrize("cs", [False, True])
@pytest.mark.parametrize("forced", [False, True])
def test_shorthands_against_transliteration(cs, forced):
    subs = mods.shorthand_table(ARGS, cs)
    assert subs, "no substitutions"
    T = mods.sft_shorthands(ARGS, {"CaseSensitive": cs}, forced)
    for w in shorthand_inputs(subs, 1):
        hit = mods.shorthand_norm(w, cs) in subs
        want = set(mods.shorthand_outputs(w, subs, cs)) if hit else {w}
        if not forced or not hit:
            want.add(w)
        assert outputs(T, w) == want, (w, cs, forced)


def test_shorthand_table_matches_constructor_semantics():
    subs = mods.shorthand_table(ARGS, False)
    # 'savecred' and 'smartcard' share 's'; 'sa' and 'sm' are the shortest unique prefixes
    assert subs["savecred"] == ["sa", "sav", "save", "savec", "savecr", "savecre"]
    assert subs["sa"] == subs["savecred"]
    # 'profile' is unique from 'p'; 'noprofile' from 'n'... but 'netonly' shares 'n'
    assert subs["noprofile"][0] == "no"
    # the full form is not among its own options
    assert "user" not in subs["user"]
    # a key ending with a value character keeps it as the suffix of its options
    assert all(o.endswith(":") for o in subs.get("x:", ["x:"]))


@pytest.mark.parametrize("forced", [False, True])
def test_swap_long_short_against_transliteration(forced):
    table = mods.swap_table(ARGS)
    assert table["-c"] == ["-Command", "-cmd"] and table["/user"] == ["-u"]
    T = mods.sft_swap_long_short(ARGS, forced)
    for w in ["-c", "-Command", "-cmd", "-C", "/user", "-u", "x", "", "/savecred"]:
        want = set(table.get(w, [w])) | ({w} if not forced or w not in table else set())
        assert outputs(T, w) == want, w


# ------------------------------------------------------------------------- replay checks
def test_replay_accepts_exactly_the_modelled_steps():
    cases = []
    p = {"Probability": "0.5"}
    for key in mods.REGEX_STATEMENTS:
        par = dict(p, RegexMatch=key[0], RegexReplace=key[1], CaseSensitive=False)
        T = mods.sft_regex(par, False)
        cases.append(("Regex", par, T))
    cases.append(("Shorthands", dict(p, CaseSensitive=False),
                  mods.sft_shorthands(ARGS, {"CaseSensitive": False}, False)))
    cases.append(("ReorderArgs", dict(p, SwapLongShortForm=True), mods.sft_swap_long_short(ARGS, False)))
    args_json = [[list(a.aliases), a.value_count, a.redundant] for a in ARGS]
    for name, par, T in cases:
        ins = regex_inputs(7, 40) if name == "Regex" else shorthand_inputs(mods.shorthand_table(ARGS, False), 2)
        for w in ins:
            if any(c in LT for c in w):
                continue
            outs = outputs(T, w, limit=50)
            for x in outs:
                assert replay.step_ok(name, par, w, x, args_json), (name, par, w, x)
            # a perturbed output is rejected unless it is itself an output
            for x in list(outs)[:3]:
                y = x + "q"
                assert replay.step_ok(name, par, w, y, args_json) == (y in outs), (name, w, y)


# ---------------------------------------------------------------------- whole commands
P = "0.5"
E2E_ARGS = [af.Arg(("/user",), 1), af.Arg(("/savecred",), 0), af.Arg(("/smartcard",), 0),
            af.Arg(("-Command", "-c"), 1), af.Arg(("-o",), 1)]
E2E_MODS = [
    ("RandomCase", {"AppliesTo": ["argument"], "Probability": P}),
    ("Regex", {"AppliesTo": ["argument"], "Probability": P, "RegexMatch": "/?/",
               "RegexReplace": "//", "CaseSensitive": False}),
    ("ReorderArgs", {"AppliesTo": ["argument"], "Probability": P, "SwapLongShortForm": True}),
    ("Shorthands", {"AppliesTo": ["argument"], "Probability": P, "CaseSensitive": False}),
    ("UrlTransformer", {"AppliesTo": ["url"], "Probability": P, "PathTraversal": True,
                        "LeaveOutDoubleSlashes": True, "SubstituteSlashes": True, "IpToHex": True}),
]
E2E_COMMANDS = ["runas /savecred x", "tool -c whoami", "curl http://10.0.0.1/a -o y",
                "curl https://h/x"]


def forward_samples(profile, command, rnd, n):
    """Random generator outputs, built forwards through the exact per-stage word images."""
    toks = af.tokenize(command, profile.args)
    trs = profile.transducers()
    out = set()
    for _ in range(n):
        pieces = []
        for tok in toks:
            y = tok.content
            for name, T, active in profile._token_stages(trs, tok, sfa.literal(y)):
                if not active:
                    continue
                img = T.word_image(y) if hasattr(T, "word_image") else sfa.image(sfa.literal(y), T)
                y = sfa.random_word(img, rnd, max_len=60) or y
            pieces.append(y)
        s = ""
        for i, (tok, piece) in enumerate(zip(toks, pieces)):
            s += piece
            if i < len(toks) - 1 and tok.content[-1:] not in af.VALUE_CHARS:
                s += " "
        out.add(s)
    return out


@pytest.mark.parametrize("command", E2E_COMMANDS)
def test_whole_commands_generate_explain_and_replay(command):
    profile = af.ToolProfile("t", 0, E2E_MODS, E2E_ARGS, "windows")
    assert profile.skipped() == []
    rnd = random.Random(command)
    L, exact = profile.closure_sound(command)
    assert exact == ("10.0.0.1" not in command)
    for x in forward_samples(profile, command, rnd, 25):
        assert L.accepts(x), x                       # the closure contains every output
        trace = profile.explain(command, x)
        assert trace is not None, x                  # exact membership agrees
        doc = {"command": command, "witness": x, "trace": trace, "model": profile.replay_model()}
        ok, why = replay.check(doc)
        assert ok, (x, why)
    # words of the (super)set: membership decided, and every positive one replays
    for _ in range(25):
        x = sfa.random_word(L, rnd, max_len=80)
        if x is None:
            continue
        trace = profile.explain(command, x)
        if exact:
            assert trace is not None, x
        if trace is not None:
            ok, why = replay.check({"command": command, "witness": x, "trace": trace,
                                    "model": profile.replay_model()})
            assert ok, (x, why)


def test_ip_superset_words_outside_the_generator_are_refuted():
    profile = af.ToolProfile("t", 0, E2E_MODS, E2E_ARGS, "windows")
    c = "curl http://10.0.0.1/a -o y"
    assert profile.generates(c, "curl http://167772161/a -o y")
    assert profile.generates(c, "curl http://0xa000001/a -o y")
    assert not profile.generates(c, "curl http://167772162/a -o y")
    assert not profile.generates(c, "curl http://NaN/a -o y")
    # the superset is refined to the exact answer
    ok, x = profile.escapes(c, sfa.any_string())
    assert ok is True


def test_disabling_a_forced_modifier_abstains():
    """With Probability 1 a Regex must apply, so an ablation that switches it off would analyse
    outputs the generator cannot produce: the profile is out of domain instead."""
    mods = [("RandomCase", {"AppliesTo": ["argument"], "Probability": "0.5"}),
            ("Regex", {"AppliesTo": ["argument"], "Probability": "1", "RegexMatch": "^(.)c$",
                       "RegexReplace": "$1command", "CaseSensitive": False})]
    p = af.ToolProfile("t", 0, mods, [], "windows")
    p.transducers()
    try:
        af.set_enabled("six")
        q = af.ToolProfile("t", 0, mods, [], "windows")
        with pytest.raises(af.OutOfDomain):
            q.transducers()
    finally:
        af.set_enabled("all")
