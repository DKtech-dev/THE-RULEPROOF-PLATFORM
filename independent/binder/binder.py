"""Independent Sigma-to-automaton binder for the CommandLine field.

Given a Sigma rule (YAML) and an assignment of truth values to its non-CommandLine atoms, it
computes an automaton for L_v, the set of command lines for which the rule holds. It was
written from the specification documents only (see README.md); it does not import or read
RuleProof's producer code.

Public entry points:
    load_rule(path)                     -> dict (the YAML document)
    Rule(doc)                           -> parsed rule: .formula, .cl_atoms, .other_atoms
    Rule.compile(part)                  -> per-atom DFAs over the partition
    Rule.kleene(cube, dfas, part)       -> (T, F) DFAs (rule definitely true / false)
    Rule.matches(cube, s)               -> direct (non-automaton) reference matcher
"""

from __future__ import annotations

import base64
import re
import unicodedata

try:
    import re._parser as sre_parse          # Python >= 3.11
    import re._constants as sre_c
except ImportError:                          # pragma: no cover
    import sre_parse                         # type: ignore
    import sre_constants as sre_c            # type: ignore

import yaml

from fa import (ANY, NFA, DFA, Partition, cs_norm, cs_of_cps, cs_union, cs_complement,
                cs_contains, determinize, const_dfa, complement, d_and, d_or)

UNICODE_VERSION = unicodedata.unidata_version


class Unsupported(Exception):
    """The rule uses a construct outside the implemented semantics."""


# =========================================================================== YAML loading

class _StrictLoader(yaml.SafeLoader):
    pass


def _no_dup_mapping(loader, node, deep=False):
    keys = set()
    for k, _v in node.value:
        key = loader.construct_object(k, deep=deep)
        if key in keys:
            raise Unsupported(f"duplicate YAML key {key!r}")
        keys.add(key)
    return loader.construct_mapping(node, deep=deep)


_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_dup_mapping)


def load_rule(path):
    with open(path, "rb") as fh:
        data = fh.read()
    if len(data) > 1_000_000:
        raise Unsupported("rule file larger than 1,000,000 bytes")
    text = data.decode("utf-8")
    docs = list(yaml.load_all(text, Loader=_StrictLoader))
    docs = [d for d in docs if d is not None]
    if len(docs) != 1:
        raise Unsupported("multi-document rule (collection)")
    doc = docs[0]
    if "action" in doc:
        raise Unsupported("collection action")
    return doc


# =========================================================================== case folding

def fold_cp(c: int) -> int:
    """semantics.md: the single-code-point casefold(), else the single-code-point lower(), else
    the code point itself (CaseFold.v: a per-code-point, length-preserving fold)."""
    ch = chr(c)
    f = ch.casefold()
    if len(f) == 1:
        return ord(f)
    lo = ch.lower()
    if len(lo) == 1:
        return ord(lo)
    return c


_INV = None


def _inverse_fold():
    global _INV
    if _INV is None:
        inv: dict = {}
        for c in range(0x110000):
            f = fold_cp(c)
            if f != c:
                inv.setdefault(f, []).append(c)
        _INV = inv
    return _INV


def fold_class(c: int) -> tuple:
    """{d : fold(d) = fold(c)}: the characters a case-insensitive literal c matches."""
    f = fold_cp(c)
    members = list(_inverse_fold().get(f, []))
    if fold_cp(f) == f:
        members.append(f)
    if c not in members:          # cannot happen (fold(c) = f), kept as a guard
        members.append(c)
    return cs_of_cps(members)


# =========================================================================== wildcard patterns

DASHES = ("-", "/", "\u2013", "\u2014", "\u2015")
DASH_CS = cs_of_cps(ord(x) for x in DASHES)
_WINDASH_RE = re.compile("\\B[-/]\\b")      # pySigma's rule, Python str (Unicode) semantics

# tokens: ("lit", cp) | ("star",) | ("one",) | ("dash",)


def parse_wildcard(value: str):
    """semantics.md: '*' any string, '?' one code point; '\\*', '\\?', '\\\\' escape; a backslash
    before any other character (or at the end) is literal. Returns segments: a list whose items
    are str (plain run of literal characters) or "*" / "?" markers given as tuples."""
    segs = []
    acc = []
    i = 0
    while i < len(value):
        ch = value[i]
        if ch == "\\":
            if i + 1 < len(value) and value[i + 1] in "*?\\":
                acc.append(value[i + 1])
                i += 2
                continue
            acc.append("\\")
            i += 1
            continue
        if ch in "*?":
            if acc:
                segs.append("".join(acc))
                acc = []
            segs.append(("star",) if ch == "*" else ("one",))
            i += 1
            continue
        acc.append(ch)
        i += 1
    if acc:
        segs.append("".join(acc))
    return segs


def segs_has_special(segs):
    return any(not isinstance(s, str) for s in segs)


def windash_segs(segs):
    """Mark the dash positions pySigma's windash would expand (regex applied per plain run)."""
    out = []
    count = 0
    for s in segs:
        if not isinstance(s, str):
            out.append(s)
            continue
        i = 0
        for m in _WINDASH_RE.finditer(s):
            if m.start() > i:
                out.append(s[i:m.start()])
            out.append(("dash",))
            count += 1
            i = m.end()
        if i < len(s):
            out.append(s[i:])
    if count > 3:
        raise Unsupported(f"windash with {count} > 3 dash positions")
    return out


def segs_to_tokens(segs):
    toks = []
    for s in segs:
        if isinstance(s, str):
            toks.extend(("lit", ord(c)) for c in s)
        else:
            toks.append(s)
    return toks


def tokens_nfa(toks, cased: bool) -> NFA:
    """Whole-value match of a token list (Glob.v gmatch; CaseFold.v cimatch)."""
    a = NFA()
    q = a.add()
    a.start = q
    for t in toks:
        if t[0] == "star":
            a.edge(q, ANY, q)
            continue
        if t[0] == "one":
            cs = ANY
        elif t[0] == "dash":
            cs = DASH_CS if cased else cs_union(*(fold_class(ord(x)) for x in DASHES))
        else:
            cs = cs_of_cps([t[1]]) if cased else fold_class(t[1])
        r = a.add()
        a.edge(q, cs, r)
        q = r
    a.finals = {q}
    return a


def tokens_match(toks, s: str, cased: bool) -> bool:
    """Direct reference matcher (dynamic programming over positions)."""
    def eq(t, ch):
        c = ord(ch)
        if t[0] == "one":
            return True
        if t[0] == "dash":
            return any((ch == d) if cased else fold_cp(c) == fold_cp(ord(d)) for d in DASHES)
        return c == t[1] if cased else fold_cp(c) == fold_cp(t[1])
    cur = {0}
    def close(S):
        S = set(S)
        changed = True
        while changed:
            changed = False
            for i in list(S):
                if i < len(toks) and toks[i][0] == "star" and i + 1 not in S:
                    S.add(i + 1)
                    changed = True
        return S
    cur = close(cur)
    for ch in s:
        nxt = set()
        for i in cur:
            if i < len(toks):
                if toks[i][0] == "star":
                    nxt.add(i)
                elif eq(toks[i], ch):
                    nxt.add(i + 1)
        cur = close(nxt)
        if not cur:
            return False
    return len(toks) in cur


# =========================================================================== regular expressions

_ASCII_SPACE = cs_of_cps([0x20, 0x09, 0x0A, 0x0D, 0x0C, 0x0B])
_ASCII_DIGIT = ((0x30, 0x39),)
_ASCII_WORD = cs_norm([(0x30, 0x39), (0x41, 0x5A), (0x61, 0x7A), (0x5F, 0x5F)])
_CATEGORY = {
    sre_c.CATEGORY_DIGIT: _ASCII_DIGIT,
    sre_c.CATEGORY_NOT_DIGIT: cs_complement(_ASCII_DIGIT),
    sre_c.CATEGORY_SPACE: _ASCII_SPACE,
    sre_c.CATEGORY_NOT_SPACE: cs_complement(_ASCII_SPACE),
    sre_c.CATEGORY_WORD: _ASCII_WORD,
    sre_c.CATEGORY_NOT_WORD: cs_complement(_ASCII_WORD),
}
NL = ord("\n")
MAX_REPEAT = 200


def _ascii_case_close(cs):
    """Close a charset under ASCII letter case (Python re with ASCII | IGNORECASE)."""
    extra = []
    for lo, hi in cs:
        for a, b, d in ((0x41, 0x5A, 32), (0x61, 0x7A, -32)):
            x, y = max(lo, a), min(hi, b)
            if x <= y:
                extra.append((x + d, y + d))
    return cs_union(cs, extra)


class _RxNFA:
    """Thompson NFA with assertion edges: kind in {'bos', 'eol', 'eos'}."""

    def __init__(self):
        self.edges = []     # per state: list of (kind, payload, dst); kind 'c'|'e'|'a'

    def add(self):
        self.edges.append([])
        return len(self.edges) - 1


def _rx_build(nfa: _RxNFA, items, flags):
    """Returns (start, end) fragment for a parsed sub-pattern."""
    s = nfa.add()
    cur = s
    for op, av in items:
        a, b = _rx_item(nfa, op, av, flags)
        nfa.edges[cur].append(("e", None, a))
        cur = b
    return s, cur


def _rx_charset(op, av, flags):
    ic = bool(flags & re.IGNORECASE)
    if op == sre_c.LITERAL:
        cs = cs_of_cps([av])
        return _ascii_case_close(cs) if ic else cs
    if op == sre_c.NOT_LITERAL:
        cs = cs_of_cps([av])
        return cs_complement(_ascii_case_close(cs) if ic else cs)
    if op == sre_c.ANY:
        return ANY if flags & re.DOTALL else cs_complement(cs_of_cps([NL]))
    if op == sre_c.IN:
        neg = False
        parts = []
        for iop, iav in av:
            if iop == sre_c.NEGATE:
                neg = True
            elif iop == sre_c.LITERAL:
                parts.append(((iav, iav),))
            elif iop == sre_c.RANGE:
                parts.append(((iav[0], iav[1]),))
            elif iop == sre_c.CATEGORY:
                if iav not in _CATEGORY:
                    raise Unsupported(f"regex category {iav}")
                parts.append(_CATEGORY[iav])
            else:
                raise Unsupported(f"regex class item {iop}")
        cs = cs_union(*parts) if parts else ()
        if ic:
            cs = _ascii_case_close(cs)
        return cs_complement(cs) if neg else cs
    return None


def _rx_item(nfa, op, av, flags):
    cs = _rx_charset(op, av, flags)
    if cs is not None:
        a, b = nfa.add(), nfa.add()
        if cs:
            nfa.edges[a].append(("c", cs_norm(cs), b))
        return a, b
    if op == sre_c.SUBPATTERN:
        _group, add, dele, sub = av
        for fl in (add, dele):
            if fl & ~(re.IGNORECASE | re.DOTALL):
                raise Unsupported("regex local flag other than i/s")
        f2 = (flags | add) & ~dele
        return _rx_build(nfa, sub, f2)
    if op == sre_c.BRANCH:
        _x, alts = av
        a, b = nfa.add(), nfa.add()
        for alt in alts:
            s, e = _rx_build(nfa, alt, flags)
            nfa.edges[a].append(("e", None, s))
            nfa.edges[e].append(("e", None, b))
        return a, b
    if op in (sre_c.MAX_REPEAT, sre_c.MIN_REPEAT):   # laziness does not change the language
        lo, hi, sub = av
        unbounded = hi == sre_c.MAXREPEAT
        if lo > MAX_REPEAT or (not unbounded and hi > MAX_REPEAT):
            raise Unsupported(f"regex repetition bound {lo},{hi} > {MAX_REPEAT}")
        a = nfa.add()
        cur = a
        for _ in range(lo):
            s, e = _rx_build(nfa, sub, flags)
            nfa.edges[cur].append(("e", None, s))
            cur = e
        if unbounded:
            s, e = _rx_build(nfa, sub, flags)
            loop = nfa.add()
            nfa.edges[cur].append(("e", None, loop))
            nfa.edges[loop].append(("e", None, s))
            nfa.edges[e].append(("e", None, loop))
            return a, loop
        end = nfa.add()
        nfa.edges[cur].append(("e", None, end))
        for _ in range(hi - lo):
            s, e = _rx_build(nfa, sub, flags)
            nfa.edges[cur].append(("e", None, s))
            nfa.edges[e].append(("e", None, end))
            cur = e
        return a, end
    if op == sre_c.AT:
        kind = {sre_c.AT_BEGINNING: "bos", sre_c.AT_BEGINNING_STRING: "bos",
                sre_c.AT_END: "eol", sre_c.AT_END_STRING: "eos"}.get(av)
        if kind is None:
            raise Unsupported(f"regex anchor {av} (word boundary)")
        a, b = nfa.add(), nfa.add()
        nfa.edges[a].append(("a", kind, b))
        return a, b
    raise Unsupported(f"regex construct {op}")


def regex_search_nfa(pattern: str, ignorecase=False, dotall=False) -> NFA:
    """NFA for {w : Python re.search(pattern, w, re.ASCII | flags) succeeds}.

    Anchors (no MULTILINE): '^' and '\\A' hold at position 0 only; '$' at the end or before a
    final newline; '\\Z' at the end only (semantics.md)."""
    if re.search(r"(?<!\\)\(\?#", pattern):
        raise Unsupported("regex comment")
    flags = re.ASCII | (re.IGNORECASE if ignorecase else 0) | (re.DOTALL if dotall else 0)
    try:
        parsed = sre_parse.parse(pattern, flags)
    except Exception as e:  # noqa: BLE001  (invalid in Python's re)
        raise Unsupported(f"regex rejected by Python re: {e}")
    gflags = parsed.state.flags
    if gflags & (re.MULTILINE | re.VERBOSE | re.LOCALE):
        raise Unsupported("regex flag m/x/L")
    if gflags & re.UNICODE and not gflags & re.ASCII:
        raise Unsupported("regex unicode flag")
    rx = _RxNFA()
    s0, f0 = _rx_build(rx, list(parsed), gflags)

    # Product with the context (started, endc): started = a character was consumed before the
    # current position; endc 0 = free, 1 = the rest is '' or '\n', 2 = the rest is ''.
    out = NFA()
    ids: dict = {}

    def sid(key):
        j = ids.get(key)
        if j is None:
            j = ids[key] = out.add()
            work.append(key)
        return j

    work: list = []
    pre0 = sid(("pre", 0))
    out.start = pre0
    suf = {e: sid(("suf", e)) for e in (0, 1, 2)}
    out.finals = set(suf.values())
    while work:
        key = work.pop()
        me = ids[key]
        if key[0] == "pre":
            out.edge(me, ANY, sid(("pre", 1)))
            out.epsilon(me, sid(("rx", s0, key[1], 0)))
            continue
        if key[0] == "suf":
            e = key[1]
            if e == 0:
                out.edge(me, ANY, me)
            elif e == 1:
                out.edge(me, ((NL, NL),), suf[2])
            continue
        _t, q, st, e = key
        if q == f0:
            out.epsilon(me, suf[e])
        for kind, pay, r in rx.edges[q]:
            if kind == "e":
                out.epsilon(me, sid(("rx", r, st, e)))
            elif kind == "a":
                if pay == "bos":
                    if st == 0:
                        out.epsilon(me, sid(("rx", r, st, e)))
                elif pay == "eol":
                    out.epsilon(me, sid(("rx", r, st, max(e, 1))))
                else:
                    out.epsilon(me, sid(("rx", r, st, 2)))
            else:
                if e == 0:
                    out.edge(me, pay, sid(("rx", r, 1, 0)))
                elif e == 1 and cs_contains(pay, NL):
                    out.edge(me, ((NL, NL),), sid(("rx", r, 1, 2)))
    return out


# =========================================================================== rules

STRING_MODS = {"contains", "startswith", "endswith", "windash", "cased", "base64offset"}
KNOWN_UNSUPPORTED = {"wide", "utf16", "utf16le", "utf16be", "base64", "cidr", "lt", "lte", "gt",
                     "gte", "fieldref", "expand", "neq", "minute", "hour", "day", "week",
                     "month", "year", "m"}


def _atom_text(key, value):
    return f"{key}: {value!r}"


def _struct_key(field, mods, v):
    """A structural spelling of a plain string atom, (field, "str", (tokens, cased)), with tokens
    ('*',), ('?',) or ('c', ch). Used only to match cube atom ids when the metadata has no
    source texts (older exports), and as a cross-check otherwise."""
    if not isinstance(v, str) or any(m not in ("contains", "startswith", "endswith", "cased",
                                               "all") for m in mods):
        return None
    segs = parse_wildcard(v)
    toks = []
    for sg in segs:
        if isinstance(sg, str):
            toks.extend(("c", ch) for ch in sg)
        else:
            toks.append(("*",) if sg[0] == "star" else ("?",))
    if ("contains" in mods or "endswith" in mods) and toks[:1] != [("*",)]:
        toks = [("*",)] + toks
    if ("contains" in mods or "startswith" in mods) and toks[-1:] != [("*",)]:
        toks = toks + [("*",)]
    return repr((field, "str", (tuple(toks), "cased" in mods)))


class ClAtom:
    """A CommandLine predicate: ('pat', tokens, cased) | ('re', pattern, i, s) | ('const', b)."""

    def __init__(self, kind, *args, text=""):
        self.kind = kind
        self.args = args
        self.text = text

    def key(self):
        return (self.kind,) + tuple(tuple(a) if isinstance(a, list) else a for a in self.args)

    def nfa(self) -> NFA | None:
        if self.kind == "pat":
            return tokens_nfa(self.args[0], self.args[1])
        if self.kind == "re":
            return regex_search_nfa(self.args[0], self.args[1], self.args[2])
        return None

    def match(self, s: str) -> bool:
        if self.kind == "pat":
            return tokens_match(self.args[0], s, self.args[1])
        if self.kind == "re":
            fl = re.ASCII | (re.I if self.args[1] else 0) | (re.S if self.args[2] else 0)
            return re.search(self.args[0], s, fl) is not None
        return self.args[0]


# formula: ("true",) ("false",) ("cl", idx) ("ext", text) ("not", f) ("and", [fs]) ("or", [fs])

def f_and(fs):
    fs = list(fs)
    return fs[0] if len(fs) == 1 else ("and", fs)


def f_or(fs):
    fs = list(fs)
    return fs[0] if len(fs) == 1 else ("or", fs)


class Rule:
    def __init__(self, doc, field="CommandLine"):
        self.doc = doc
        self.field = field
        self.cl_atoms: list[ClAtom] = []
        self._cl_index: dict = {}
        self.other_atoms: dict = {}      # text -> (field, key, value)
        self.struct_keys: dict = {}      # structural atom id (see _struct_key) -> text
        det = doc.get("detection")
        if not isinstance(det, dict):
            raise Unsupported("no detection mapping")
        for k in det:
            if k == "timeframe":
                raise Unsupported("timeframe")
        if "correlation" in doc or "filter" in doc and "rules" in doc.get("filter", {}):
            raise Unsupported("correlation/filter rule")
        self.searches = {k: v for k, v in det.items() if k != "condition"}
        cond = det.get("condition")
        if cond is None:
            raise Unsupported("no condition")
        conds = cond if isinstance(cond, list) else [cond]
        self.search_f = {}
        self.formula = f_or([self._parse_condition(c) for c in conds])

    # ------------------------------------------------------------------ atoms
    def _cl(self, atom: ClAtom):
        k = atom.key()
        if k not in self._cl_index:
            self._cl_index[k] = len(self.cl_atoms)
            self.cl_atoms.append(atom)
        return ("cl", self._cl_index[k])

    def _item(self, key, value):
        if not isinstance(key, str):
            raise Unsupported(f"non-string field key {key!r}")
        parts = key.split("|")
        field, mods = parts[0], parts[1:]
        if field == "":
            raise Unsupported("fieldless modifier key")
        for m in mods:
            if m != m.lower() or m.strip() != m:
                raise Unsupported(f"modifier not in lower case: {m!r}")
            if m in KNOWN_UNSUPPORTED and field == self.field:
                raise Unsupported(f"modifier {m}")
        if len(set(mods)) != len(mods):
            raise Unsupported("repeated modifier")
        values = value if isinstance(value, list) else [value]
        if isinstance(value, list) and not value:
            raise Unsupported("empty value list")
        is_all = "all" in mods
        if field != self.field:
            fs = []
            for v in values:
                if isinstance(v, (dict, list)):
                    raise Unsupported("nested detection value")
                t = _atom_text(key, v)
                self.other_atoms.setdefault(t, (field, key, v))
                sk = _struct_key(field, mods, v)
                if sk is not None:
                    self.struct_keys.setdefault(sk, t)
                fs.append(("ext", t))
            return f_and(fs) if is_all else f_or(fs)
        mods2 = [m for m in mods if m != "all"]
        fs = [self._cl_value(key, mods2, v) for v in values]
        return f_and(fs) if is_all else f_or(fs)

    def _cl_value(self, key, mods, v):
        text = _atom_text(key, v)
        if isinstance(v, (dict, list)):
            raise Unsupported("nested detection value")
        for m in mods:
            if m not in STRING_MODS | {"re", "i", "s", "exists"}:
                raise Unsupported(f"modifier {m} on {self.field}")
        if "exists" in mods:
            if mods != ["exists"] or not isinstance(v, bool):
                raise Unsupported("exists with other modifiers or non-Boolean value")
            return ("true",) if v else ("false",)      # the command line is present
        if v is None:
            if mods:
                raise Unsupported("null with modifiers")
            return ("false",)                          # a present string is not null
        if "re" in mods:
            rest = [m for m in mods if m != "re"]
            if any(m not in ("i", "s") for m in rest):
                raise Unsupported(f"re combined with {rest}")
            if not isinstance(v, str):
                raise Unsupported("re on a non-string value")
            return self._cl(ClAtom("re", v, "i" in rest, "s" in rest, text=text))
        if "i" in mods or "s" in mods:
            raise Unsupported("i/s without re")
        if not isinstance(v, str):
            raise Unsupported(f"non-string value {v!r} on {self.field}")
        segs = parse_wildcard(v)
        variants = [segs]
        seen = set()
        for m in mods:
            if m in seen:
                raise Unsupported("repeated modifier")
            seen.add(m)
            if m == "windash":
                variants = [windash_segs(s) for s in variants]
            elif m == "base64offset":
                if any(segs_has_special(s) for s in variants):
                    raise Unsupported("base64offset on a wildcard or windash value")
                new = []
                for s in variants:
                    data = "".join(s).encode("utf-8")
                    for i in range(3):
                        enc = base64.b64encode(b" " * i + data)
                        st = (0, 2, 3)[i]
                        en = (None, -3, -2)[(len(data) + i) % 3]
                        new.append([enc[st:en].decode()])
                variants = new
            elif m in ("contains", "startswith", "endswith"):
                if sum(x in seen for x in ("contains", "startswith", "endswith")) > 1:
                    raise Unsupported("ambiguous combination of contains/startswith/endswith")
                new = []
                for s in variants:
                    s = list(s)
                    if m in ("contains", "endswith") and not (s and s[0] == ("star",)):
                        s = [("star",)] + s
                    if m in ("contains", "startswith") and not (s and s[-1] == ("star",)):
                        s = s + [("star",)]
                    new.append(s)
                variants = new
        cased = "cased" in mods
        atoms = [self._cl(ClAtom("pat", segs_to_tokens(s), cased, text=text)) for s in variants]
        return f_or(atoms)

    def _search(self, name):
        if name in self.search_f:
            return self.search_f[name]
        if name not in self.searches:
            raise Unsupported(f"unresolved identifier {name}")
        body = self.searches[name]
        if isinstance(body, dict):
            if not body:
                raise Unsupported("empty search")
            f = f_and([self._item(k, v) for k, v in body.items()])
        elif isinstance(body, list):
            if not body:
                raise Unsupported("empty search")
            fs = []
            for el in body:
                if isinstance(el, dict):
                    if not el:
                        raise Unsupported("empty map")
                    fs.append(f_and([self._item(k, v) for k, v in el.items()]))
                else:
                    raise Unsupported("keyword search (fieldless values)")
            f = f_or(fs)
        else:
            raise Unsupported("keyword search (fieldless value)")
        self.search_f[name] = f
        return f

    # ------------------------------------------------------------------ conditions
    def _parse_condition(self, text):
        if not isinstance(text, str):
            raise Unsupported("non-string condition")
        if "|" in text:
            raise Unsupported("condition pipe (aggregation)")
        toks = re.findall(r"\(|\)|[^\s()]+", text)
        pos = [0]

        def peek():
            return toks[pos[0]] if pos[0] < len(toks) else None

        def take():
            t = peek()
            pos[0] += 1
            return t

        def p_or():
            fs = [p_and()]
            while peek() == "or":
                take()
                fs.append(p_and())
            return f_or(fs)

        def p_and():
            fs = [p_not()]
            while peek() == "and":
                take()
                fs.append(p_not())
            return f_and(fs)

        def p_not():
            if peek() == "not":
                take()
                return ("not", p_not())
            return p_prim()

        def p_prim():
            t = take()
            if t is None:
                raise Unsupported("truncated condition")
            if t == "(":
                f = p_or()
                if take() != ")":
                    raise Unsupported("unbalanced parentheses")
                return f
            if t in ("1", "any", "all") and peek() == "of":
                take()
                pat = take()
                if pat is None:
                    raise Unsupported("truncated quantifier")
                names = self._expand(pat)
                fs = [self._search(n) for n in names]
                return f_and(fs) if t == "all" else f_or(fs)
            if t.isdigit() and peek() == "of":
                raise Unsupported(f"{t} of (N > 1)")
            if t.lower() in ("and", "or", "not", "of", "them") or t in (")",):
                raise Unsupported(f"unexpected token {t!r} (keywords must be lower case)")
            return self._search(t)

        f = p_or()
        if pos[0] != len(toks):
            raise Unsupported(f"trailing tokens in condition: {toks[pos[0]:]}")
        return f

    def _expand(self, pat):
        names = [n for n in self.searches]
        if pat == "them":
            out = [n for n in names if not n.startswith("_")]
        else:
            rx = re.compile("".join(".*" if c == "*" else re.escape(c) for c in pat) + r"\Z")
            out = [n for n in names if rx.match(n)
                   and (pat.startswith("_") or not n.startswith("_"))]
        if not out:
            raise Unsupported(f"quantifier pattern {pat!r} matches no identifier")
        return out

    # ------------------------------------------------------------------ evaluation
    def charsets(self):
        sets = set()
        self._nfas = []
        for a in self.cl_atoms:
            n = a.nfa()
            self._nfas.append(n)
            if n is not None:
                sets |= n.labels()
        return sets

    def compile(self, part: Partition):
        """One minimal DFA per CommandLine atom over the partition."""
        if not hasattr(self, "_nfas"):
            self.charsets()
        out = []
        for a, n in zip(self.cl_atoms, self._nfas):
            out.append(determinize(n, part) if n is not None else const_dfa(part.size, a.args[0]))
        return out

    def ext_atoms_in_formula(self):
        out = set()

        def go(f):
            if f[0] == "ext":
                out.add(f[1])
            elif f[0] == "not":
                go(f[1])
            elif f[0] in ("and", "or"):
                for g in f[1]:
                    go(g)
        go(self.formula)
        return out

    def kleene(self, cube: dict, dfas, k: int, free_value=None):
        """(T, F): DFAs of the command lines on which the rule is definitely true / false under
        the partial assignment cube (text -> bool), by strong Kleene evaluation (Kleene.v eval3).
        free_value, if given, is a dict text -> bool used for atoms the cube does not mention."""
        top, bot = const_dfa(k, True), const_dfa(k, False)
        memo: dict = {}

        # go(f) = (T, F, det): det means no unknown atom below f, so that F = complement(T)
        # (computed lazily: only T is built for determinate subformulas).
        def tf(r):
            T, F, det = r
            return T, (complement(T) if det else F)

        def go(f):
            key = id(f)
            if key in memo:
                return memo[key]
            t = f[0]
            if t == "true":
                r = (top, None, True)
            elif t == "false":
                r = (bot, None, True)
            elif t == "cl":
                r = (dfas[f[1]], None, True)
            elif t == "ext":
                v = cube.get(f[1])
                if v is None and free_value is not None:
                    v = free_value.get(f[1])
                r = (bot, bot, False) if v is None else ((top if v else bot), None, True)
            elif t == "not":
                c = go(f[1])
                if c[2]:
                    r = (complement(c[0]), None, True)
                else:
                    a, b = tf(c)
                    r = (b, a, False)
            else:
                kids = [go(g) for g in f[1]]
                is_and = t == "and"
                comb_t = d_and if is_and else d_or
                comb_f = d_or if is_and else d_and
                T = top if is_and else bot
                for c in kids:
                    T = comb_t(T, c[0])
                if all(c[2] for c in kids):
                    r = (T, None, True)
                else:
                    F = bot if is_and else top
                    for c in kids:
                        F = comb_f(F, tf(c)[1])
                    r = (T, F, False)
            memo[key] = r
            return r
        return tf(go(self.formula))

    def matches(self, cube: dict, s: str, free_value=None):
        """Direct three-valued evaluation of the rule on the command line s (no automata)."""
        def go(f):
            t = f[0]
            if t == "true":
                return True
            if t == "false":
                return False
            if t == "cl":
                return self.cl_atoms[f[1]].match(s)
            if t == "ext":
                v = cube.get(f[1])
                if v is None and free_value is not None:
                    v = free_value.get(f[1])
                return v
            if t == "not":
                v = go(f[1])
                return None if v is None else not v
            vals = [go(g) for g in f[1]]
            if t == "and":
                if False in vals:
                    return False
                return None if None in vals else True
            if True in vals:
                return True
            return None if None in vals else False
        return go(self.formula)


# =========================================================================== domains

# ECMAScript String.prototype.trim: WhiteSpace and LineTerminator code points (ECMA-262).
JS_WS = cs_of_cps([0x09, 0x0B, 0x0C, 0x20, 0xA0, 0xFEFF, 0x1680, *range(0x2000, 0x200B),
                   0x202F, 0x205F, 0x3000, 0x0A, 0x0D, 0x2028, 0x2029])
BMP = ((0, 0xD7FF), (0xE000, 0xFFFF))


def domain_charsets():
    return {BMP, JS_WS}


def domain_dfa(part: Partition, domain: str) -> DFA:
    """'all': BMP*; 'trimmed': non-empty BMP words with no leading/trailing JS whitespace."""
    k = part.size
    bmp = part.syms(BMP)
    ws = part.syms(JS_WS)
    if domain == "all":
        return DFA(k, [[0 if a in bmp else 1 for a in range(k)], [1] * k], [True, False])
    if domain != "trimmed":
        raise Unsupported(f"domain {domain}")
    # 0 start, 1 last char non-ws, 2 last char ws, 3 dead
    def row(first):
        r = []
        for a in range(k):
            if a not in bmp:
                r.append(3)
            elif a in ws:
                r.append(3 if first else 2)
            else:
                r.append(1)
        return r
    return DFA(k, [row(True), row(False), row(False), [3] * k], [False, True, False, False])


def in_domain(s: str, domain: str) -> bool:
    if any(not cs_contains(BMP, ord(c)) for c in s):
        return False
    if domain == "all":
        return True
    return bool(s) and not cs_contains(JS_WS, ord(s[0])) and not cs_contains(JS_WS, ord(s[-1]))
