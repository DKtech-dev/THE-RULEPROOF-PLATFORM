"""Admission and exact translation of the supported Python-regex fragment to the IR.

Semantics fixed by semantics.md: `re.search(pattern, value, re.ASCII | [re.I] | [re.S])`.
The pattern is parsed with Python's own regex parser (re._parser) so that the syntax is
exactly Python's; the *semantics* of each node is re-implemented here.

Admitted: literals, `.`, character classes (ranges, negation, \\d \\w \\s and negations,
ASCII semantics), alternation, (non-)capturing groups without inline flags, greedy and lazy
quantifiers with bounded counters, and the anchors ^ \\A $ \\Z at positions where they can be
resolved structurally (see `_concat`).  Everything else raises Unsupported.
"""

import re

from . import charset as CS
from . import ir
from .errors import Unsupported

try:
    from re import _parser as sre_parse
    from re import _constants as C
except ImportError:  # pragma: no cover
    import sre_parse
    import sre_constants as C

MAX_COUNTER = 1000
MAX_FORMS = 64
MAX_IR = 20000

_DIGIT = ((0x30, 0x39),)
_SPACE = ((0x09, 0x0D), (0x20, 0x20))
_WORD = ((0x30, 0x39), (0x41, 0x5A), (0x5F, 0x5F), (0x61, 0x7A))
_CATS = {
    C.CATEGORY_DIGIT: _DIGIT,
    C.CATEGORY_NOT_DIGIT: CS.complement(_DIGIT),
    C.CATEGORY_SPACE: _SPACE,
    C.CATEGORY_NOT_SPACE: CS.complement(_SPACE),
    C.CATEGORY_WORD: _WORD,
    C.CATEGORY_NOT_WORD: CS.complement(_WORD),
}
_UPPER = ((0x41, 0x5A),)
_LOWER = ((0x61, 0x7A),)


def _ascii_lower(s):
    up = CS.intersect(s, _UPPER)
    rest = CS.intersect(s, CS.complement(_UPPER))
    return CS.union(rest, tuple((lo + 32, hi + 32) for lo, hi in up))


def _ascii_close(s):
    """Code points c with ascii_lower(c) in ascii_lower(s)  (re.I | re.A semantics)."""
    low = _ascii_lower(s)
    lows = CS.intersect(low, _LOWER)
    return CS.union(low, tuple((lo - 32, hi - 32) for lo, hi in lows))


class _Ctx:
    def __init__(self, ignorecase, dotall):
        self.i = ignorecase
        self.s = dotall
        self.size = 0


def _charset_node(ctx, ivs, negate=False):
    s = CS.norm(ivs)
    if ctx.i:
        s = _ascii_close(s)
    if negate:
        s = CS.complement(s)
    return ir.cset(s)


def _in_items(ctx, items):
    negate = False
    ivs = []
    for op, av in items:
        if op is C.NEGATE:
            negate = True
        elif op is C.LITERAL:
            ivs.append((av, av))
        elif op is C.RANGE:
            ivs.append((av[0], av[1]))
        elif op is C.CATEGORY:
            if av not in _CATS:
                raise Unsupported(f"regex category {av} not supported")
            ivs.extend(_CATS[av])
        else:
            raise Unsupported(f"regex class item {op} not supported")
    return _charset_node(ctx, ivs, negate)


# A "form" is (start_anchored: bool, core: IR, end: None | "Z" | "$")
def _concat(f1, f2):
    l1, c1, r1 = f1
    l2, c2, r2 = f2
    if r1 is not None:
        if not ir.is_eps(c2) or l2:
            raise Unsupported("regex: end anchor followed by consuming / start-anchored content")
        if r2 is None:
            r = r1
        elif r1 == "Z" or r2 == "Z":
            r = "Z"
        else:
            r = "$"
        return (l1, c1, r)
    if l2:
        if not ir.is_eps(c1):
            raise Unsupported("regex: start anchor after consuming content")
        return (True, c2, r2)
    return (l1, ir.cat(c1, c2), r2)


def _seq_forms(ctx, items):
    forms = [(False, ir.EPS, None)]
    for item in items:
        nf = _node_forms(ctx, item)
        new = []
        for a in forms:
            for b in nf:
                new.append(_concat(a, b))
        forms = list(dict.fromkeys(new))
        if len(forms) > MAX_FORMS:
            raise Unsupported("regex: too many anchor combinations", "budget")
    return forms


def _node_forms(ctx, item):
    op, av = item
    ctx.size += 1
    if ctx.size > MAX_IR:
        raise Unsupported("regex too large", "budget")
    if op is C.LITERAL:
        return [(False, _charset_node(ctx, [(av, av)]), None)]
    if op is C.NOT_LITERAL:
        return [(False, _charset_node(ctx, [(av, av)], negate=True), None)]
    if op is C.ANY:
        if ctx.s:
            return [(False, ir.ALLCHAR, None)]
        return [(False, ir.cset(CS.complement(((10, 10),))), None)]
    if op is C.IN:
        return [(False, _in_items(ctx, av), None)]
    if op is C.BRANCH:
        out = []
        for alt_items in av[1]:
            out.extend(_seq_forms(ctx, alt_items))
        out = list(dict.fromkeys(out))
        if len(out) > MAX_FORMS:
            raise Unsupported("regex: too many anchor combinations", "budget")
        return out
    if op is C.SUBPATTERN:
        group, add_flags, del_flags, sub = av
        if add_flags or del_flags:
            raise Unsupported("regex: inline flag groups not supported")
        return _seq_forms(ctx, sub)
    if op in (C.MAX_REPEAT, C.MIN_REPEAT):
        lo, hi, sub = av
        inner = _seq_forms(ctx, sub)
        if len(inner) != 1 or inner[0][0] or inner[0][2] is not None:
            raise Unsupported("regex: anchor inside a quantified group")
        core = inner[0][1]
        unbounded = hi == C.MAXREPEAT
        if lo > MAX_COUNTER or (not unbounded and hi > MAX_COUNTER):
            raise Unsupported("regex: repetition counter too large", "budget")
        if unbounded:
            if lo == 0:
                node = ir.star(core)
            else:
                node = ir.cat(ir.loop(core, lo, lo), ir.star(core))
        else:
            node = ir.loop(core, lo, hi)
        return [(False, node, None)]
    if op is C.AT:
        if av is C.AT_BEGINNING or av is C.AT_BEGINNING_STRING:
            return [(True, ir.EPS, None)]
        if av is C.AT_END:
            return [(False, ir.EPS, "$")]
        if av is C.AT_END_STRING:
            return [(False, ir.EPS, "Z")]
        raise Unsupported(f"regex anchor {av} (word boundary etc.) not supported")
    raise Unsupported(f"regex construct {op} not supported")


def _form_language(form):
    l, core, r = form
    pre = ir.EPS if l else ir.SIGMA_STAR
    if r is None:
        return ir.cat(pre, core, ir.SIGMA_STAR)
    if r == "Z":
        return ir.cat(pre, core)
    return ir.cat(pre, core, ir.opt(ir.lit("\n")))


_CACHE = {}


def python_flags(ignorecase, dotall):
    return re.ASCII | (re.IGNORECASE if ignorecase else 0) | (re.DOTALL if dotall else 0)


def translate(pattern: str, ignorecase: bool, dotall: bool):
    """IR of {v : re.search(pattern, v, flags) is not None}.  Raises Unsupported."""
    key = (pattern, ignorecase, dotall)
    if key in _CACHE:
        r = _CACHE[key]
        if isinstance(r, Unsupported):
            raise r
        return r
    try:
        res = _translate(pattern, ignorecase, dotall)
    except Unsupported as e:
        _CACHE[key] = e
        raise
    _CACHE[key] = res
    return res


def _translate(pattern, ignorecase, dotall):
    flags = python_flags(ignorecase, dotall)
    try:
        re.compile(pattern, flags)
    except (re.error, OverflowError, RecursionError) as e:
        raise Unsupported(f"regex does not compile in Python: {e}", "malformed")
    try:
        parsed = sre_parse.parse(pattern, flags)
    except Exception as e:  # pragma: no cover
        raise Unsupported(f"regex parse failed: {e}", "malformed")
    if parsed.state.flags != flags:
        raise Unsupported("regex: inline global flags are not supported")
    ctx = _Ctx(ignorecase, dotall)
    forms = _seq_forms(ctx, list(parsed))
    lang = ir.alt(*[_form_language(f) for f in forms])
    if ir.size(lang) > MAX_IR:
        raise Unsupported("regex IR too large", "budget")
    return lang
