"""Regular-expression front end: a Python/PCRE-subset parser producing a small AST, plus
Thompson NFA construction with start/end assertions.

Supported (exactly): literals, escapes (\\d \\D \\w \\W \\s \\S ASCII classes, \\t \\n \\r \\f \\v \\0,
\\xHH, \\uHHHH, \\UHHHHHHHH, escaped punctuation), '.', character classes with ranges/negation,
groups ( ), (?: ), (?P<n> ), leading global flags (?i) (?s), scoped (?i: ),
alternation, quantifiers * + ? {n} {n,} {n,m} {,m} and their lazy forms, anchors ^ $ \\A \\Z \\z.
Lazy quantifiers do not change the *set* of strings that contain a match, so they are exact here.

Other features raise Unsupported, including regex comments, back-references, look-around,
word boundaries, atomic groups, possessive quantifiers and alternate character-class modes.
An Unsupported regex makes the containing atom UNKNOWN; it can never produce a proof.

AST node tuples:
  ('set', CharSet)        one character from the set
  ('cat', [nodes])        concatenation
  ('alt', [nodes])        alternation
  ('rep', node, lo, hi)   repetition, hi=None for unbounded
  ('bol',) ('eol',)       zero-width start / strict end of subject
  ('soft_eol',)          zero-width end or position before one final newline
"""
from __future__ import annotations
import re
from .charset import CharSet

MAX_REPEAT = 1000          # bounded-repetition expansion limit (resource control)


class Unsupported(Exception):
    pass


DIGIT = CharSet.rng("0", "9")
WORD = CharSet([(ord("a"), ord("z")), (ord("A"), ord("Z")), (ord("0"), ord("9")), (ord("_"), ord("_"))])
SPACE = CharSet.of(" \t\n\r\f\v")
NEWLINE = CharSet.of("\n")
_BRACED_REPEAT = re.compile(r"\{(?:([0-9]+)|([0-9]*),([0-9]*))\}")


class _Parser:
    def __init__(self, pattern: str, ignorecase: bool, dotall: bool):
        self.p = pattern
        self.i = 0
        self.ci = ignorecase
        self.dotall = dotall

    def peek(self, k=0):
        j = self.i + k
        return self.p[j] if j < len(self.p) else None

    def take(self):
        c = self.p[self.i]
        self.i += 1
        return c

    def parse(self):
        # leading global inline flags, e.g. (?i) or (?is)
        while self.p.startswith("(?", self.i) and self._global_flags():
            pass
        node = self.alt()
        if self.i != len(self.p):
            raise Unsupported(f"unexpected {self.p[self.i]!r} at {self.i}")
        return node

    def _global_flags(self):
        j = self.i + 2
        flags = ""
        while j < len(self.p) and self.p[j].isalpha():
            flags += self.p[j]
            j += 1
        if j < len(self.p) and self.p[j] == ")" and flags:
            for f in flags:
                if f == "i":
                    self.ci = True
                elif f == "s":
                    self.dotall = True
                elif f == "a":      # the reference regex dialect is ASCII
                    pass
                else:
                    raise Unsupported(f"inline flag {f}")
            self.i = j + 1
            return True
        return False

    def alt(self):
        branches = [self.cat()]
        while self.peek() == "|":
            self.take()
            branches.append(self.cat())
        return branches[0] if len(branches) == 1 else ("alt", branches)

    def cat(self):
        items = []
        while self.peek() is not None and self.peek() not in "|)":
            items.append(self.quant())
        if len(items) == 1:
            return items[0]
        return ("cat", items)

    def quant(self):
        atom = self.atom()
        while True:
            c = self.peek()
            brace = _BRACED_REPEAT.match(self.p, self.i) if c == "{" else None
            if c == "*":
                self.take(); atom = ("rep", atom, 0, None)
            elif c == "+":
                self.take(); atom = ("rep", atom, 1, None)
            elif c == "?":
                self.take(); atom = ("rep", atom, 0, 1)
            elif brace:
                lo, hi = self._brace_quant(brace)
                atom = ("rep", atom, lo, hi)
            else:
                return atom
            nxt = self.peek()
            if nxt == "?":
                self.take()            # lazy: same language
            elif nxt == "+":
                raise Unsupported("possessive quantifier")

    def _brace_quant(self, match):
        exact, lower, upper = match.groups()
        if any(len(v.lstrip("0")) > len(str(MAX_REPEAT)) for v in (exact, lower, upper) if v):
            raise Unsupported("repetition bound too large")
        lo = int((exact or lower or "").lstrip("0") or "0")
        hi = lo if exact is not None else int(upper.lstrip("0") or "0") if upper else None
        if lo > MAX_REPEAT or (hi is not None and (hi > MAX_REPEAT or hi < lo)):
            raise Unsupported("repetition bound too large or invalid")
        self.i = match.end()
        return lo, hi

    def _set(self, cs: CharSet):
        if self.ci:
            cs = cs.casefold_closure(ascii_only=True)
        return ("set", cs)

    def atom(self):
        c = self.take()
        if c == "(":
            return self.group()
        if c == "[":
            return self.charclass()
        if c == ".":
            return ("set", CharSet.any() if self.dotall else NEWLINE.complement())
        if c == "^":
            return ("bol",)
        if c == "$":
            return ("soft_eol",)
        if c == "\\":
            return self.escape(in_class=False)
        if c in "*+?":
            raise Unsupported("nothing to repeat")
        return self._set(CharSet.of(c))

    def group(self):
        if self.peek() == "?":
            self.take()
            k = self.peek()
            if k == ":":
                self.take()
            elif k == "P" and self.peek(1) == "<":
                self.i += 2
                while self.peek() not in (">", None):
                    self.take()
                self.take()
            elif k == "<" and self.peek(1) not in ("=", "!"):
                self.take()
                while self.peek() not in (">", None):
                    self.take()
                self.take()
            elif k == "#":
                raise Unsupported("inline regex comments")
            elif k is not None and k.isalpha():
                # scoped flags (?i:...) ; (?i) mid-pattern is an error in Python 3.11+
                flags = ""
                while self.peek() is not None and self.peek().isalpha():
                    flags += self.take()
                if self.peek() != ":":
                    raise Unsupported("global flag not at start")
                self.take()
                saved = (self.ci, self.dotall)
                for f in flags:
                    if f == "i":
                        self.ci = True
                    elif f == "s":
                        self.dotall = True
                    else:
                        raise Unsupported(f"scoped flag {f}")
                node = self.alt()
                if self.peek() != ")":
                    raise Unsupported("unterminated group")
                self.take()
                self.ci, self.dotall = saved
                return node
            else:
                raise Unsupported(f"group construct (?{k}")
        node = self.alt()
        if self.peek() != ")":
            raise Unsupported("unterminated group")
        self.take()
        return node

    def escape(self, in_class: bool):
        if self.peek() is None:
            raise Unsupported("trailing backslash")
        c = self.take()
        table = {"d": DIGIT, "D": DIGIT.complement(), "w": WORD, "W": WORD.complement(),
                 "s": SPACE, "S": SPACE.complement()}
        if c in table:
            return ("set", table[c]) if not in_class else table[c]
        simple = {"t": "\t", "n": "\n", "r": "\r", "f": "\f", "v": "\v", "a": "\a"}
        if c in simple:
            ch = simple[c]
        elif c == "0" or (c in "1234567" and (
                in_class or all(x is not None and x in "01234567" for x in (self.peek(), self.peek(1))))):
            digits = c
            while len(digits) < 3 and self.peek() is not None and self.peek() in "01234567":
                digits += self.take()
            if int(digits, 8) > 255:
                raise Unsupported("octal escape outside byte range")
            ch = chr(int(digits, 8))
        elif c in "xuU":
            n = {"x": 2, "u": 4, "U": 8}[c]
            h = self.p[self.i:self.i + n]
            if len(h) != n or any(x not in "0123456789abcdefABCDEF" for x in h):
                raise Unsupported("bad hex escape")
            self.i += n
            ch = chr(int(h, 16))
        elif not in_class and c in "AZz":
            return ("bol",) if c == "A" else ("eol",)
        elif c == "b" and in_class:
            ch = "\b"
        elif c.isalnum():
            raise Unsupported(f"escape \\{c}")      # \b \B \1 \p \N \G ...
        else:
            ch = c
        if in_class:
            return CharSet.of(ch)
        return self._set(CharSet.of(ch))

    def charclass(self):
        neg = False
        if self.peek() == "^":
            self.take(); neg = True
        cs = CharSet()
        first = True
        while True:
            c = self.peek()
            if c is None:
                raise Unsupported("unterminated class")
            if c == "]" and not first:
                self.take()
                break
            first = False
            if c == "[" and self.peek(1) in (":", "=", "."):
                raise Unsupported("POSIX class")
            item = self._class_item()
            if isinstance(item, str) and self.peek() == "-" and self.peek(1) not in ("]", None):
                self.take()
                hi = self._class_item()
                if not isinstance(hi, str):
                    raise Unsupported("bad range")
                if ord(hi) < ord(item):
                    raise Unsupported("bad range order")
                cs = cs.union(CharSet.rng(item, hi))
            elif isinstance(item, str):
                cs = cs.union(CharSet.of(item))
            else:
                cs = cs.union(item)
        if self.ci:
            cs = cs.casefold_closure(ascii_only=True)
        if neg:
            cs = cs.complement()
        return ("set", cs)

    def _class_item(self):
        c = self.take()
        if c == "\\":
            r = self.escape(in_class=True)
            if isinstance(r, CharSet) and len(r.iv) == 1 and r.iv[0][0] == r.iv[0][1]:
                return chr(r.iv[0][0])
            return r
        return c


def parse_regex(pattern: str, ignorecase=False, dotall=False):
    return _Parser(pattern, ignorecase, dotall).parse()


# ---------------------------------------------------------------------------
# NFA
# ---------------------------------------------------------------------------
class NFA:
    """Thompson NFA. trans[s] = list[(CharSet, t)], eps[s] = list[t],
    bol[s]/eol[s] = targets reachable by a start-/end-of-string assertion."""
    __slots__ = ("trans", "eps", "bol", "eol", "soft_eol", "start", "accept", "_cl")

    def __init__(self):
        self.trans, self.eps, self.bol, self.eol, self.soft_eol = [], [], [], [], []
        self.start = self.accept = None
        self._cl = {}

    def new(self):
        for l in (self.trans, self.eps, self.bol, self.eol, self.soft_eol):
            l.append([])
        return len(self.trans) - 1

    def charsets(self):
        sets = [cs for row in self.trans for cs, _ in row]
        if any(self.soft_eol):
            sets.append(NEWLINE)
        return sets

    def _single_closure(self, s, flags):
        cache = self._cl
        key = (s, flags)
        r = cache.get(key)
        if r is not None:
            return r
        at_start, at_end, before_final_newline = flags
        seen = {s}
        stack = [s]
        while stack:
            u = stack.pop()
            nxt = self.eps[u]
            if at_start and self.bol[u]:
                nxt = nxt + self.bol[u]
            if at_end and self.eol[u]:
                nxt = nxt + self.eol[u]
            if (at_end or before_final_newline) and self.soft_eol[u]:
                nxt = nxt + self.soft_eol[u]
            for t in nxt:
                if t not in seen:
                    seen.add(t)
                    stack.append(t)
        r = cache[key] = frozenset(seen)
        return r

    def closure(self, states, at_start: bool, at_end: bool, before_final_newline=False):
        """Reflexive-transitive closure over epsilon (and bol/eol when the flags allow) edges.
        closure(S) is the union of the single-state closures, which are memoised."""
        flags = (at_start, at_end, before_final_newline)
        out = set()
        for s in states:
            out |= self._single_closure(s, flags)
        return frozenset(out)

    def step(self, states, ch):
        out = set()
        trans = self.trans
        for s in states:
            for cs, t in trans[s]:
                if ch in cs:
                    out.add(t)
        return out

    def accepts(self, text: str) -> bool:
        """Direct simulation (used by tests and by mixed numeric/string checks)."""
        cur = {self.start}
        for index, ch in enumerate(text):
            cur = self.closure(cur, index == 0, False, ch == "\n" and index == len(text) - 1)
            cur = self.step(cur, ch)
        return self.accept in self.closure(cur, not text, True)


MAX_NFA_STATES = 200_000


def build_nfa(ast) -> NFA:
    n = NFA()
    s, a = _build(n, ast)
    n.start, n.accept = s, a
    return n


def _build(n: NFA, node):
    if len(n.trans) > MAX_NFA_STATES:
        raise Unsupported("automaton too large")
    k = node[0]
    if k == "set":
        s, a = n.new(), n.new()
        n.trans[s].append((node[1], a))
        return s, a
    if k in ("bol", "eol", "soft_eol"):
        s, a = n.new(), n.new()
        getattr(n, k)[s].append(a)
        return s, a
    if k == "cat":
        s = n.new()
        cur = s
        for ch in node[1]:
            cs, ca = _build(n, ch)
            n.eps[cur].append(cs)
            cur = ca
        return s, cur
    if k == "alt":
        s, a = n.new(), n.new()
        for ch in node[1]:
            cs, ca = _build(n, ch)
            n.eps[s].append(cs)
            n.eps[ca].append(a)
        return s, a
    if k == "rep":
        _, sub, lo, hi = node
        parts = [sub] * lo
        if hi is None:
            parts.append(("star", sub))
        else:
            parts += [("opt", sub)] * (hi - lo)
        s = n.new()
        cur = s
        for p in parts:
            if p[0] == "star":
                ps, pa = _build(n, p[1])
                loop_in, loop_out = n.new(), n.new()
                n.eps[loop_in] += [ps, loop_out]
                n.eps[pa] += [ps, loop_out]
                n.eps[cur].append(loop_in)
                cur = loop_out
            elif p[0] == "opt":
                ps, pa = _build(n, p[1])
                out = n.new()
                n.eps[cur] += [ps, out]
                n.eps[pa].append(out)
                cur = out
            else:
                ps, pa = _build(n, p)
                n.eps[cur].append(ps)
                cur = pa
        return s, cur
    raise ValueError(f"unknown node {k}")
