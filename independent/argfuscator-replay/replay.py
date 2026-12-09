"""Independent replay of ArgFuscator generation traces (research extension).

An evasion witness reported against an ArgFuscator model comes with a *generation trace*: for
every token of the original command, the sequence of modifier applications that turns the token
into its part of the witness. This program accepts the witness only if

1. its own tokenisation and typing of the command (re-implemented here from ArgFuscator's
   ``Modifier.CommandTokenise``, sharing no code with RuleProof) yields the trace's tokens and
   types, and the tokenisation is faithful: printing the unmodified tokens gives back the command
   (up to runs of separators), so the generator did not re-spell it;
2. each trace step is a modifier the model enables, for a token type the modifier applies to,
   applied in the generator's order (CharacterInsertion, FilePathTransformer,
   OptionCharSubstitution, QuoteInsertion, RandomCase, Sed among the modelled ones; Sed as one
   step per compiled statement, FilePathTransformer as one per enabled rewrite), with nothing
   skipped out of order;
3. each step's output is one the modifier's ``GenerateOutput`` can produce from its input --
   decided by a direct recursive reading of that code, not by an automaton. For Sed this is a
   simulation of its search-and-replace loop over UTF-16 code units, with the statements
   filtered as the generator does at the start of the modifier, restricted to well-formed runs
   (each replacement replaces an occurrence of its Find string; see ruleproof.argfuscator);
4. the outputs, joined the way the GUI joins tokens, spell the witness exactly.

It needs only the trace file (``{"command", "witness", "model": {"modifiers", "arguments"},
"trace"}``) and the ECMAScript case table shipped with RuleProof as data
(``src/ruleproof/data/js_case_tables.json``, generated from Node by
``scripts/gen_js_case_tables.js``).

Usage: python replay.py trace.json [more.json ...]   -> prints CONFIRMED / REFUTED per file
"""
from __future__ import annotations

import json
import os
import re
import sys

SEP, VALUE, OPTION, QUOTES = " ", "=:", "/-", "\"'"
ORDER = ["CharacterInsertion", "FilePathTransformer", "OptionCharSubstitution", "QuoteInsertion",
         "RandomCase", "Regex", "ReorderArgs", "Sed", "Shorthands", "UrlTransformer"]
TRIM = set("\t\n\v\f\r       　﻿") | {
    chr(c) for c in range(0x2000, 0x200B)}

_HERE = os.path.dirname(os.path.abspath(__file__))
_TABLE = os.path.join(_HERE, "..", "..", "src", "ruleproof", "data", "js_case_tables.json")
with open(_TABLE, encoding="utf-8") as _fh:
    _raw = json.load(_fh)
LOWER = {chr(int(k)): v for k, v in _raw["lower"].items()}
UPPER = {chr(int(k)): v for k, v in _raw["upper"].items()}


def js_lower(c):
    return LOWER.get(c, c)


def js_upper(c):
    return UPPER.get(c, c)


# ----------------------------------------------------------------------------- tokenisation
def known(args, text):
    for aliases, vc, _ in args:
        if text in aliases:
            return vc
    return None


def tokenise(command, args):
    i, j = 0, len(command)
    while i < j and command[i] in TRIM:
        i += 1
    while j > i and command[j - 1] in TRIM:
        j -= 1
    cmd = command[i:j]
    toks, cur, quote, seen = [], "", None, False
    for k, ch in enumerate(cmd):
        if cur == "":
            seen = False
        after = cmd[k + 1] if k + 1 < len(cmd) else None
        splits = quote is None and (ch == SEP or (not seen and ch in VALUE and after not in ("\\", "/")))
        if splits:
            if ch != SEP:
                cur += ch
            if cur:
                toks.append(cur)
            cur = ""
        else:
            if quote is not None and ch == quote:
                quote = None
            elif quote is None and ch in QUOTES:
                quote = ch
            cur += ch
            vc = known(args, cur)
            if len(cur) == 2 and cur[0] == "-" and vc is not None:
                toks.append(cur)
                cur = ""
                if vc == 0 and k + 1 < len(cmd) and cmd[k + 1] != SEP:
                    cur = toks[-1][0]
        seen = seen or ch in VALUE
    if cur:
        toks.append(cur)
    return toks


_LT = "\n\r  "


def typed(toks):
    types = ["command"] + ["argument"] * (len(toks) - 1)
    for i in range(1, len(toks)):
        prev, x = toks[i - 1], toks[i]
        t = re.sub(r"(['\"])([^" + _LT + r"]*?)\1", r"\2", x)
        if prev[-1] in VALUE or not (t[:1] in OPTION and t != ""):
            types[i] = "value"
            if (re.search(r"wmic(\.exe)?", toks[0], re.I | re.A)
                    and "disabled" not in types[1:i + 1]
                    and not (types[i - 1] == "argument" and prev[-1] in VALUE)):
                types[i] = "disabled"
        if (re.fullmatch(r"(?:\\\\[^\\]+|[a-zA-Z]:|\.[\\/])((?:\\[^\\]+)+\\)?([^<>:]*)", t, re.S)
                or re.fullmatch(r"[^<>:]+\.[a-zA-Z0-9]{2,4}", t, re.S)):
            types[i] = "path"
        if (re.fullmatch(r"/[a-zA-Z0-9\-_ .]+/[a-zA-Z0-9\-_/ .]+", t) or t.startswith("~/")
                or t == "/tmp"):
            types[i] = "path"
        if t == "-":
            types[i] = "path"
        if re.match(r"(HKLM|HKCC|HKCR|HKCU|HKU|HKEY_(LOCAL_MACHINE|CURRENT_CONFIG|CLASSES_ROOT|"
                    r"CURRENT_USER|USERS))", t, re.I | re.A):
            types[i] = "disabled"
        if (t.startswith("http:") or t.startswith("https:")
                or re.search(r"[12]?[0-9]?[0-9]\.[12]?[0-9]?[0-9]\.[12]?[0-9]?[0-9]\.[12]?[0-9]?[0-9]", t)):
            types[i] = "url"
    return types


# ----------------------------------------------------------------------------- modifier steps
def prob(p):
    try:
        return float(p.get("Probability"))
    except (TypeError, ValueError):
        return 0.0


def can_insert(before, after, params):
    """CharacterInsertion.GenerateOutput (included token): can it turn before into after?"""
    chars = set("".join(params["Characters"]))
    off = params.get("Offset") or 0
    off = int(float(off)) if off != "" else 0
    forced = prob(params) >= 1
    lead_vc = before[:1] in OPTION and before != "" and before[-1:] in VALUE
    last = len(before) - 1 if lead_vc else len(before)
    if lead_vc and last < off:                      # generator artefact: out of the domain
        return False
    if after[:off] != before[:off] or (last < len(before) and after[-1:] != before[-1:]):
        return False
    body = before[off:last]
    out = after[off:len(after) - (len(before) - last)]

    # forward simulation: positions j in `out` reachable after reading body[:i]
    reach = {0}
    for ch in body:
        nxt = set()
        for j in reach:
            if j < len(out) and out[j] == ch:
                k, n = j + 1, 0
                while True:
                    if n >= 1 or not forced:
                        nxt.add(k)
                    if k < len(out) and out[k] in chars:
                        k, n = k + 1, n + 1
                    else:
                        break
        reach = nxt
        if not reach:
            return False
    return len(out) in reach


def _q(ch):
    return ch.isascii() and (ch.isalnum() or ch in "-/")


def can_quote_part(before, after):
    """QuoteInsertion.AddQuotes on one space-free part: a '"' may follow any character of
    [a-zA-Z0-9-/] whose successor is in that class or is the end; if an odd number were added,
    the last '"' of the result (added or original) is deleted.

    go(i, j, odd, deleted): before[i:] still to read, after[j:] still to match, ``odd`` the
    parity of quotes added so far, ``deleted`` whether the deleted quote has been placed (after
    it no '"' of any origin may occur)."""
    reach = {(0, False, False)}                     # (j, odd, deleted)
    n = len(before)
    for i, ch in enumerate(before):
        nxt_ch = before[i + 1] if i + 1 < n else ""
        emitted = set()                              # states after handling before[i] itself
        for j, odd, deleted in reach:
            if ch == '"':
                if deleted:
                    continue
                if j < len(after) and after[j] == '"':
                    emitted.add((j + 1, odd, False))
                emitted.add((j, odd, True))          # this quote is the one the fix deletes
            elif j < len(after) and after[j] == ch:
                emitted.add((j + 1, odd, deleted))
        eligible = ch != '"' and _q(ch) and (nxt_ch == "" or _q(nxt_ch))
        reach = set(emitted)
        if eligible:
            for j, odd, deleted in emitted:
                if deleted:
                    continue
                if j < len(after) and after[j] == '"':
                    reach.add((j + 1, not odd, False))
                reach.add((j, not odd, True))        # added, then deleted by the fix
        if not reach:
            return False
    return any(j == len(after) and odd == deleted for j, odd, deleted in reach)


def can_quote(before, after):
    bp, ap = before.split(SEP), after.split(SEP)
    return len(bp) == len(ap) and all(can_quote_part(b, a) for b, a in zip(bp, ap))


def can_option(before, after, params):
    O = "".join(params["OutputOptionChars"])
    if after == before:
        return True
    ok = before != "" and before[0] in O and (len(before) == 1 or before[1] not in O)
    return ok and after != "" and after[0] in O and after[1:] == before[1:]


def can_case(before, after):
    reach = {0}
    for c in before:
        f = js_upper(c) if js_lower(c) == c else js_lower(c)
        nxt = set()
        for j in reach:
            if after.startswith(c, j):
                nxt.add(j + len(c))
            if after.startswith(f, j):
                nxt.add(j + len(f))
        reach = nxt
        if not reach:
            return False
    return len(after) in reach


# ----------------------------------------------------------------------------- FilePathTransformer
# FilePathTransformer.ts, read directly: up to three String.replace calls with a global regular
# expression and a callback. For a given input, the matches are fixed (Python's re finds the same
# ones for these patterns); the possible outputs are the concatenations of the unmatched text and,
# per match, one of the callback's outcomes -- written here as a regular expression.
KEYWORDS = ["debug", "system32", "compile", "winsxs", "temp", "update"]
KEYWORDS_NIX = ["/usr/bin", "/usr/sbin", "/etc", "/var", "/var/log", "/var/lib", "/tmp",
                "/usr/libexec", "/usr/share", "/usr/local"]
WINDOW = re.compile(r"([^\\/])([\\/])([^\\/])")
SLASH_RUN = re.compile(r"(?<!:)(?:/+|\\+)")


def flag(v):
    return v is True or (isinstance(v, str) and v.strip().lower() == "true")


def outcomes(before, pattern, choices):
    """Regex for every output of before.replace(pattern /g, callback) given, per match m,
    the regex of the callback's possible results choices(m)."""
    out, last = [], 0
    for m in pattern.finditer(before):
        out.append(re.escape(before[last:m.start()]))
        out.append("(?:" + choices(m) + ")")
        last = m.end()
    out.append(re.escape(before[last:]))
    return "".join(out)


def can_traverse(before, after, params):
    p = prob(params)
    if flag(params.get("ValidFilePaths")):
        if not before.startswith("/"):
            return after == before
        return any(after == x + "/.." * x.count("/") + before for x in KEYWORDS_NIX)

    def choices(m):
        a, b, c = (re.escape(x) for x in m.groups())
        opts = "|".join(re.escape(k + m.group(2) + ".." + m.group(2)) for k in KEYWORDS)
        opts += "|" + re.escape("." + m.group(2))
        replaced = a + b + "(?:" + opts + ")+" + c
        return replaced if p >= 1 else replaced + "|" + re.escape(m.group(0))
    return re.fullmatch(outcomes(before, WINDOW, choices), after, re.S) is not None


def can_substitute(before, after, params):
    p = prob(params)

    def choices(m):
        same = re.escape(m.group(0))
        if m.start() == 0:
            return same
        swapped = re.escape(("/" if m.group(0)[0] == "\\" else "\\") * len(m.group(0)))
        return swapped if p >= 1 else same + "|" + swapped
    return re.fullmatch(outcomes(before, SLASH_RUN, choices), after, re.S) is not None


def can_extra(before, after, params):
    p = prob(params)
    if p < 1 and after == before:                # the token-level CoinFlip
        return True

    def choices(m):
        a, b, c = (re.escape(x) for x in m.groups())
        more = a + b + b + "+" + c
        return more if p >= 1 else more + "|" + re.escape(m.group(0))
    return re.fullmatch(outcomes(before, WINDOW, choices), after, re.S) is not None


def fpt_steps(params):
    out = []
    if flag(params.get("PathTraversal")):
        out.append(can_traverse)
    if flag(params.get("SubstituteSlashes")):
        out.append(can_substitute)
    if flag(params.get("ExtraSlashes")):
        out.append(can_extra)
    return out


# ----------------------------------------------------------------------------- Sed
# Sed.ts / Types/Sed.ts, read directly: statements compiled from the 'SedStatements' text; per
# token, the statements whose Find occurs at the start of the modifier are applied in order to
# the evolving content. Strings are handled as UTF-16 code units, as in JavaScript.
_SED = re.compile(r"\As/((?:[^/\\]|\\(?:\\|/))+?)/((?:[^/\\]|\\(?:\\|/))*?)/([ig])?\Z")


def sed_compile(text):
    out = []
    for line in str(text or "").split("\n"):
        m = _SED.match(line) if line else None
        if m is None:
            continue
        un = lambda t: re.sub(r"\\(\\|/)", r"\1", t)
        out.append((un(m.group(1)), un(m.group(2)).split("|"), bool(m.group(3) and "i" in m.group(3))))
    return out


def units(s):
    b = s.encode("utf-16-le", "surrogatepass")
    return tuple(int.from_bytes(b[i:i + 2], "little") for i in range(0, len(b), 2))


def upper_units(us):
    """toUpperCase on a code-unit string (code point by code point)."""
    out = []
    s = bytes(b for u in us for b in u.to_bytes(2, "little")).decode("utf-16-le", "surrogatepass")
    for ch in s:
        out.extend(units(js_upper(ch) if ord(ch) <= 0xFFFF else ch.upper()))
    return tuple(out)


def index_of(s, f, start=0):
    if start > len(s):
        return -1
    for i in range(start, len(s) - len(f) + 1):
        if s[i:i + len(f)] == f:
            return i
    return -1


def string_index(s, f, ci):
    return index_of(upper_units(s), upper_units(f)) if ci else index_of(s, f)


def well_formed(s, i, f, ci):
    """The replacement at i replaces an occurrence of Find (per character, case-insensitively
    for a case-insensitive statement)."""
    w = s[i:i + len(f)]
    if len(w) < len(f):
        return False
    if not ci:
        return w == f
    return all(upper_units((a,)) == upper_units((b,)) for a, b in zip(w, f))


def can_sed_statement(before, after, find, reps, ci, p):
    s0, goal, f = units(before), units(after), units(find)
    forced = p >= 1
    todo = [(s0, string_index(s0, f, ci), True)]
    seen = set()
    while todo:
        s, i, first = todo.pop()
        if (s, i, first) in seen:
            continue
        seen.add((s, i, first))
        if i < 0:
            if s == goal:
                return True
            continue
        for r in set(reps):
            ru = units(r)
            # replaced (a run is kept only if it is well-formed); content before the next
            # search position is final
            # (indexOf finds exact occurrences; only the first, upper-cased search can land
            # elsewhere)
            if not (first and ci) or well_formed(s, i, f, ci):
                s2 = s[:i] + ru + s[i + len(f):]
                if s2[:i + len(ru)] == goal[:i + len(ru)]:
                    todo.append((s2, index_of(s2, f, i + len(ru) + 1), False))
            if not forced and s[:i + 1] == goal[:i + 1]:
                todo.append((s, index_of(s, f, i + len(ru) + 1), False))
    return False


def can_sed(steps, params):
    """steps: [(before, after)] for the compiled statements, in order."""
    stmts = sed_compile(params.get("SedStatements"))
    if len(steps) != len(stmts):
        return False
    start = steps[0][0] if steps else None
    p = prob(params)
    for (find, reps, ci), (before, after) in zip(stmts, steps):
        if string_index(units(start), units(find), ci) < 0:
            if after != before:                 # not among the matches at the start
                return False
        elif not can_sed_statement(before, after, find, reps, ci, p):
            return False
    return True


# ----------------------------------------------------------------------------- Regex
# Regex.ts: content.replace(new RegExp(RegexMatch, CaseSensitive ? "" : "i"), RegexReplace), the
# first match only, applied with CoinFlip(p) when the content matches. The JavaScript pattern is
# translated to Python's engine (both backtracking, leftmost, priority-ordered): '^'/'$' are the
# ends of the input, '.' excludes the four line terminators, \w is ASCII; /i without the u flag
# folds ASCII letters only for ASCII patterns. Patterns outside ASCII, or with constructs whose
# meaning differs between the engines, are refused.
def js_regex(source, ci):
    if not source.isascii():
        return None
    out, i, cls = [], 0, False
    while i < len(source):
        ch = source[i]
        if ch == "\\" and i + 1 < len(source):
            nxt = source[i + 1]
            if nxt in "bBdDsSuxck0123456789":
                return None
            out.append(ch + nxt)
            i += 2
            continue
        if cls:
            cls = ch != "]"
            out.append(ch)
        elif ch == "[":
            cls = True
            out.append(ch)
        elif ch == "^":
            out.append(r"\A")
        elif ch == "$":
            out.append(r"\Z")
        elif ch == ".":
            out.append("[^\n\r\u2028\u2029]")
        elif ch == "(" and source[i + 1:i + 2] == "?" and source[i + 2:i + 3] != ":":
            return None
        else:
            out.append(ch)
        i += 1
    return re.compile("".join(out), re.ASCII | (re.IGNORECASE if ci else 0))


def js_substitute(m, template):
    """GetSubstitution for a RegExp match: $$, $&, $n (an undefined group is empty)."""
    out, k = [], 0
    while k < len(template):
        ch = template[k]
        if ch == "$" and k + 1 < len(template):
            nxt = template[k + 1]
            if nxt == "$":
                out.append("$")
                k += 2
                continue
            if nxt == "&":
                out.append(m.group(0))
                k += 2
                continue
            if nxt.isdigit():
                two = template[k + 1:k + 3]
                if len(two) == 2 and two.isdigit() and 1 <= int(two) <= (m.re.groups or 0):
                    out.append(m.group(int(two)) or "")
                    k += 3
                    continue
                if 1 <= int(nxt) <= (m.re.groups or 0):
                    out.append(m.group(int(nxt)) or "")
                    k += 2
                    continue
        out.append(ch)
        k += 1
    return "".join(out)


def can_regex(before, after, params):
    if "$RANDOM" in str(params.get("RegexReplace", "")):
        return False
    rx = js_regex(str(params.get("RegexMatch", "")), not flag(params.get("CaseSensitive")))
    if rx is None:
        return False
    m = rx.search(before)
    if m is None:
        return after == before
    replaced = before[:m.start()] + js_substitute(m, str(params.get("RegexReplace", ""))) + before[m.end():]
    return after == replaced or (prob(params) < 1 and after == before)


# ----------------------------------------------------------------------------- ReorderArgs
def can_reorder(before, after, params, args):
    """Only SwapLongShortForm: the first argument group listing the token, minus the token."""
    if (flag(params.get("CombineShortForm")) or flag(params.get("RandomiseOrder"))
            or flag(params.get("InsertRedundantShortforms"))):
        return False
    if after == before and prob(params) < 1:
        return True
    if not flag(params.get("SwapLongShortForm")):
        return after == before
    found = [a for a in args if before in a[0]]
    alts = [z for z in found[0][0] if z != before] if found else []
    if not alts:
        return after == before
    return after in alts


# ----------------------------------------------------------------------------- Shorthands
def _norm_arg(s, cs, strip=True):
    r = s
    if strip and r[:1] in OPTION:
        r = r[1:]
    if not cs:
        r = "".join(js_lower(c) for c in r)
    if r[-1:] in VALUE:
        r = r[:-1]
    return r


def _js_replace_str(s, pat, rep):
    i = s.find(pat)
    if i < 0:
        return s
    out, k = "", 0
    while k < len(rep):
        if rep[k] == "$" and k + 1 < len(rep) and rep[k + 1] in "$&`'":
            out += {"$": "$", "&": pat, "`": s[:i], "'": s[i + len(pat):]}[rep[k + 1]]
            k += 2
        else:
            out += rep[k]
            k += 1
    return s[:i] + out + s[i + len(pat):]


def can_shorthand(before, after, params, args):
    if after == before and prob(params) < 1:
        return True
    cs = flag(params.get("CaseSensitive"))
    commands = []
    for aliases, _, _ in args:
        for a in aliases:
            n = _norm_arg(a, cs)
            if n not in commands:
                commands.append(n)
    subs = {}
    for c in commands:
        suf = c[-1] if c[-1:] in VALUE else ""
        if len(c) <= 1:
            continue
        for i in range(1, len(c)):
            if all(o[:i] != c[:i] for o in commands if o != c):
                opts = [c[:i + j] + suf for j in range(len(c) - i)]
                subs[c] = opts
                for o in opts:
                    subs[o] = opts
                break
    key = _norm_arg(before, cs)
    if key not in subs:
        return after == before
    tok = before
    suf = tok[-1] if tok[-1:] in VALUE else ""
    if suf:
        tok = tok[:-1]
    orig = _norm_arg(tok, cs, False)
    return any(after == _js_replace_str(orig, key, o + suf) for o in subs[key])


# ----------------------------------------------------------------------------- UrlTransformer
# Read on UTF-16 code units (the strings below hold lone surrogates), as JavaScript does.
def _units(s):
    b = s.encode("utf-16-le", "surrogatepass")
    return "".join(chr(int.from_bytes(b[i:i + 2], "little")) for i in range(0, len(b), 2))


URL_KEYWORDS = ["debug", "system32", "compile", "winsxs", "temp", "update"]
URL_WINDOW = re.compile(r"([^/])(/)([^/])", re.S)
URL_RUN = re.compile(r"/+")
IP = re.compile("(?:[0-9]{1,3}[^\n\r\u2028\u2029]){3}[0-9]{1,3}", re.S)


def can_url_traverse(before, after, params):
    p = prob(params)

    def choices(m):
        a, c = re.escape(m.group(1)), re.escape(m.group(3))
        opts = "|".join(re.escape(k + "/../") for k in URL_KEYWORDS)
        replaced = a + "/(?:" + opts + ")+" + c
        return replaced if p >= 1 else replaced + "|" + re.escape(m.group(0))
    return re.fullmatch(outcomes(_units(before), URL_WINDOW, choices), _units(after), re.S) is not None


def can_url_double(before, after, params):
    i = before.find("://")
    if i < 0:
        return after == before
    r = before[:i] + ":/" + before[i + 3:]
    return after == r or (prob(params) < 1 and after == before)


def can_url_substitute(before, after, params):
    p = prob(params)

    def choices(m):
        swapped = re.escape("\\" * len(m.group(0)))
        return swapped if p >= 1 else re.escape(m.group(0)) + "|" + swapped
    return re.fullmatch(outcomes(before, URL_RUN, choices), after, re.S) is not None


def can_url_ip(before, after, params):
    u = _units(before)
    m = IP.search(u)
    if m is None:
        return after == before
    if after == before and prob(params) < 1:
        return True
    parts = m.group(0).split(".")
    if len(parts) < 4:
        outs = ["NaN", "0xNaN"]
    else:
        d = [int(re.match("[0-9]+", x).group()) for x in parts[:4]]
        v = d[3] + d[2] * 256 + d[1] * 65536 + d[0] * 16777216
        outs = [str(v), "0x" + format(v, "x")]
    return any(_units(after) == u[:m.start()] + o + u[m.end():] for o in outs)


def url_steps(params):
    if flag(params.get("LeaveOutProtocol")):
        return None
    return [f for k, f in (("PathTraversal", can_url_traverse),
                           ("LeaveOutDoubleSlashes", can_url_double),
                           ("SubstituteSlashes", can_url_substitute),
                           ("IpToHex", can_url_ip)) if flag(params.get(k))]


def step_ok(name, params, before, after, args=()):
    if name == "Regex":
        return can_regex(before, after, params)
    if name == "ReorderArgs":
        return can_reorder(before, after, params, args)
    if name == "Shorthands":
        return can_shorthand(before, after, params, args)
    if name == "CharacterInsertion":
        return can_insert(before, after, params)
    if name == "QuoteInsertion":
        return prob(params) < 1 and can_quote(before, after)
    if name == "OptionCharSubstitution":
        return can_option(before, after, params)
    if name == "RandomCase":
        return prob(params) < 1 and can_case(before, after)
    return False


def spell(toks, pieces):
    """How the GUI prints token outputs: a separator after each token except the last and those
    whose original text ends with a value character."""
    out = ""
    for i, (tok, piece) in enumerate(zip(toks, pieces)):
        out += piece
        if i < len(toks) - 1 and tok[-1] not in VALUE:
            out += SEP
    return out


def collapsed(command):
    """Trimmed command, runs of separators outside quotes collapsed to one."""
    i, j = 0, len(command)
    while i < j and command[i] in TRIM:
        i += 1
    while j > i and command[j - 1] in TRIM:
        j -= 1
    out, quote, last_sep = [], None, False
    for ch in command[i:j]:
        if quote is None and ch == SEP:
            if not last_sep:
                out.append(ch)
            last_sep = True
            continue
        last_sep = False
        if quote is not None and ch == quote:
            quote = None
        elif quote is None and ch in QUOTES:
            quote = ch
        out.append(ch)
    return "".join(out)


# ----------------------------------------------------------------------------- the check
def check(doc):
    cmd, wit = doc["command"], doc["witness"]
    trace = doc["trace"]
    if trace.get("identity"):
        return wit == cmd, "identity"
    mods = dict((n, p) for n, p in doc["model"]["modifiers"])
    args = [(tuple(a[0]), a[1], a[2]) for a in doc["model"].get("arguments", [])]
    toks = tokenise(cmd, args)
    if not toks or spell(toks, toks) != collapsed(cmd):
        return False, "the generator re-spells this command: outside the validated domain"
    types = typed(toks)
    tt = trace["tokens"]
    if [t["content"] for t in tt] != toks or [t["type"] for t in tt] != types:
        return False, "tokenisation or typing differs"
    if any(0xD800 <= ord(c) <= 0xDFFF or ord(c) > 0xFFFF for c in cmd):
        return False, "outside the BMP domain"
    enabled = doc["model"].get("enabled", ["CharacterInsertion", "OptionCharSubstitution",
                                           "QuoteInsertion", "RandomCase"])
    expected_steps = [n for n in ORDER if n in mods and n in enabled and prob(mods[n]) > 0]
    pieces = []
    for t, typ in zip(tt, types):
        applicable = []
        for n in expected_steps:
            # ReorderArgs' swap loop visits every token, whatever its type
            if typ in mods[n].get("AppliesTo", []) or n == "ReorderArgs":
                if n == "UrlTransformer" and url_steps(mods[n]) is None:
                    return False, "UrlTransformer with LeaveOutProtocol is not replayed"
                k = (len(sed_compile(mods[n].get("SedStatements"))) if n == "Sed" else
                     len(fpt_steps(mods[n])) if n == "FilePathTransformer" else
                     len(url_steps(mods[n])) if n == "UrlTransformer" else 1)
                applicable += [n] * k           # Sed: one step per compiled statement;
                                                # FilePathTransformer, UrlTransformer: one per
                                                # enabled rewrite
        if [s[0] for s in t["steps"]] != applicable:
            return False, f"token {t['content']!r}: steps {[s[0] for s in t['steps']]} != {applicable}"
        cur = t["content"]
        sed = []
        fpt = fpt_steps(mods["FilePathTransformer"]) if "FilePathTransformer" in mods else []
        url = (url_steps(mods["UrlTransformer"]) or []) if "UrlTransformer" in mods else []
        for name, before, after in t["steps"]:
            if before != cur:
                return False, f"token {t['content']!r}: broken chain at {name}"
            if name == "Sed":
                sed.append((before, after))
            elif name == "FilePathTransformer":
                if not fpt.pop(0)(before, after, mods[name]):
                    return False, f"token {t['content']!r}: {name} cannot produce {after!r} from {before!r}"
            elif name == "UrlTransformer":
                if not url.pop(0)(before, after, mods[name]):
                    return False, f"token {t['content']!r}: {name} cannot produce {after!r} from {before!r}"
            elif not step_ok(name, mods[name], before, after, args):
                return False, f"token {t['content']!r}: {name} cannot produce {after!r} from {before!r}"
            cur = after
        if sed and not can_sed(sed, mods["Sed"]):
            return False, f"token {t['content']!r}: Sed cannot produce {cur!r} from {sed[0][0]!r}"
        if cur != t["output"]:
            return False, "trace output mismatch"
        pieces.append(cur)
    # CharacterInsertion artefact domain check on every token, whatever its type
    if "CharacterInsertion" in expected_steps:
        off = mods["CharacterInsertion"].get("Offset") or 0
        off = int(float(off)) if off != "" else 0
        for tok in toks:
            if tok[:1] in OPTION and tok[-1:] in VALUE and len(tok) <= off:
                return False, "generator artefact token: outside the domain"
    joined = spell(toks, pieces)
    return joined == wit, ("assembled" if joined == wit else "assembled output differs")


def main(argv):
    rc = 0
    for path in argv[1:]:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        docs = doc if isinstance(doc, list) else [doc]
        for d in docs:
            ok, why = check(d)
            print(("CONFIRMED" if ok else "REFUTED"), path, why)
            rc |= 0 if ok else 1
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
