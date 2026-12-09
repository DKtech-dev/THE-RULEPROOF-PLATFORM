"""Baseline detectors for E6 (G23): rule transforms that a defender could deploy instead of
certified hardening.

Each transform maps a SigmaHQ rule document to another Sigma rule document over the *raw*
event, so the same matcher and the same decision procedure (``universal_robustness``) evaluate
the baseline and the hardened rule. Nothing here approximates a baseline: a normaliser N is
compiled exactly into the regular language N^-1(Sigma* N(v) Sigma*) of raw command lines whose
normal form contains the normal form of the value.

* ``windash_everywhere``   B1: SigmaHQ's own countermeasure on every CommandLine string item.
* ``normalised(doc, N)``   B2/B3: matching after a character normaliser N (see ``Normaliser``).

A ``Normaliser`` is a character-level map: each code point is deleted (``delete``), or replaced
by a canonical representative of its equivalence class (``classes``); runs of whitespace
collapse to one. Multi-character mappings (U+FB05 upper-cases to "ST") are not representable by
a character normaliser and are left out; ``Normaliser.dropped_multichar`` records how many.
"""
from __future__ import annotations

import copy
import json
import os
import sys
import unicodedata
from typing import Dict, Iterable, Optional, Set

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))

from ruleproof.charset import CharSet  # noqa: E402
from ruleproof.sigma import parse_sigma_string  # noqa: E402

SURR = (0xD800, 0xDFFF)
BMP = 0xFFFF
WS = "\t\n\x0b\x0c\r "
FIELD = "CommandLine"
STRING_MODS = {"contains", "startswith", "endswith", "all", "windash", "cased"}


# ----------------------------------------------------------------------------- normalisers
class Normaliser:
    """Character normaliser: deleted set D, equivalence classes (code point -> frozenset of code
    points that normalise alike), whitespace collapse."""

    def __init__(self, name: str, delete: Set[int], groups: Iterable[Set[int]]):
        self.name = name
        self.delete = frozenset(c for c in delete if not SURR[0] <= c <= SURR[1])
        self.cls: Dict[int, frozenset] = {}
        parent: Dict[int, int] = {}

        def find(x):
            while parent.get(x, x) != x:
                parent[x] = parent.get(parent[x], parent[x])
                x = parent[x]
            return x

        for g in groups:
            g = [c for c in g if not SURR[0] <= c <= SURR[1]]
            for c in g[1:]:
                a, b = find(g[0]), find(c)
                if a != b:
                    parent[a] = b
        members: Dict[int, Set[int]] = {}
        for c in list(parent):
            members.setdefault(find(c), set()).add(c)
        for r, ms in members.items():
            ms.add(r)
            fs = frozenset(ms)
            for c in ms:
                self.cls[c] = fs
        self.dropped_multichar = 0

    def eq(self, c: int) -> frozenset:
        return self.cls.get(c, frozenset((c,)))

    def describe(self) -> dict:
        return {"name": self.name, "deleted": len(self.delete),
                "nontrivial_classes": len({id(v) for v in self.cls.values()}),
                "dropped_multichar_mappings": self.dropped_multichar}


def _case_groups(js: bool):
    """Single-character case equivalences: c ~ c.lower() and c ~ c.upper() when the result is one
    code point (Python's Unicode tables; JavaScript's toLowerCase/toUpperCase are the same full
    mappings up to the Unicode version). Returns (groups, number of multi-character mappings)."""
    groups, multi = [], 0
    for cp in range(BMP + 1):
        if SURR[0] <= cp <= SURR[1]:
            continue
        ch = chr(cp)
        for m in (ch.lower(), ch.upper()):
            if m == ch:
                continue
            if len(m) == 1:
                groups.append({cp, ord(m)})
            else:
                multi += 1
    return groups, multi


def _nfkc_groups():
    groups, multi = [], 0
    for cp in range(BMP + 1):
        if SURR[0] <= cp <= SURR[1]:
            continue
        n = unicodedata.normalize("NFKC", chr(cp))
        if n == chr(cp):
            continue
        if len(n) == 1:
            groups.append({cp, ord(n)})
        else:
            multi += 1
    return groups, multi


DASH_LIKE = ({cp for cp in range(BMP + 1)
              if not SURR[0] <= cp <= SURR[1] and unicodedata.category(chr(cp)) == "Pd"}
             | {ord("/"), 0x2212, 0x2044, 0x2215, 0xFF0F})


def generic_normaliser() -> Normaliser:
    """N1: NFKC and simple case folding (single-character mappings), Unicode dash punctuation and
    slash look-alikes folded together with '-' and '/', '"' and '^' deleted, whitespace
    collapsed. A fixed normaliser of the kind applied before matching (traffic normalisation);
    it uses no knowledge of ArgFuscator."""
    cg, m1 = _case_groups(js=False)
    ng, m2 = _nfkc_groups()
    N = Normaliser("N1-generic", {ord('"'), ord("^")}, cg + ng + [set(DASH_LIKE) | {ord("-")}])
    N.dropped_multichar = m1 + m2
    return N


def model_normaliser(tool: str, profiles_json: list) -> Normaliser:
    """N2_tool: the character-level knowledge of the tool's ArgFuscator profiles, the same that
    OMEGA's hardening has: CharacterInsertion characters and '"' (QuoteInsertion) deleted,
    OptionCharSubstitution characters folded together, JavaScript case mappings if RandomCase
    is used. Token-level modifiers are not representable by a character normaliser."""
    delete: Set[int] = set()
    opts: Set[int] = set()
    case = False
    for p in profiles_json:
        m = p["parameters"]["modifiers"]
        if "CharacterInsertion" in m:
            ch = m["CharacterInsertion"].get("Characters", "")
            delete |= {ord(c) for c in (ch if isinstance(ch, str) else "".join(ch))}
        if "QuoteInsertion" in m:
            delete.add(ord('"'))
        if "OptionCharSubstitution" in m:
            oc = m["OptionCharSubstitution"].get("OutputOptionChars", "")
            opts |= {ord(c) for c in (oc if isinstance(oc, str) else "".join(oc))}
        if "RandomCase" in m:
            case = True
    groups = [opts] if len(opts) > 1 else []
    multi = 0
    if case:
        cg, multi = _case_groups(js=True)
        groups += cg
    N = Normaliser(f"N2-{tool}", delete, groups)
    N.dropped_multichar = multi
    return N


def load_profiles_json(models_dir: str, tool: str) -> list:
    return json.load(open(os.path.join(models_dir, tool + ".json"), encoding="utf-8"))["profiles"]


# ----------------------------------------------------------------------------- regex emission
def _esc(cp: int) -> str:
    c = chr(cp)
    if cp < 0x80 and (c.isalnum() or c == "_"):
        return c
    return f"\\u{cp:04x}"


def _class(cps) -> str:
    cs = CharSet(tuple((c, c) for c in cps))
    body = []
    for lo, hi in cs.iv:
        body.append(_esc(lo) if lo == hi else f"{_esc(lo)}-{_esc(hi)}")
    return "[" + "".join(body) + "]"


def _set_cps(cs: CharSet):
    for lo, hi in cs.iv:
        yield from range(lo, hi + 1)


ANYC = "[\\s\\S]"


class _Emitter:
    def __init__(self, N: Normaliser):
        self.N = N
        self.dstar = (_class(sorted(N.delete)) + "*") if N.delete else ""
        ws = set(map(ord, WS))
        self.ws_run = _class(sorted(ws)) + _class(sorted(ws | set(N.delete))) + "*"
        self._cache: Dict[tuple, str] = {}

    def char(self, c: str, cased: bool) -> Optional[str]:
        """Regex for one value character after normalisation, or None when N deletes it."""
        cp = ord(c)
        if cp in self.N.delete:
            return None
        if c in WS:
            return self.ws_run
        key = (cp, cased)
        if key not in self._cache:
            base = CharSet.of(c) if cased else CharSet.of(c).casefold_closure()
            cps = set()
            for b in _set_cps(base):
                cps |= self.N.eq(b)
            cps -= self.N.delete
            self._cache[key] = _class(sorted(cps))
        return self._cache[key]

    def value(self, parts, cased: bool, start: bool, end: bool) -> str:
        """N^-1 of (Sigma* if not start) N(v) (Sigma* if not end), as a search-semantics regex."""
        out = ["\\A" + self.dstar] if start else []
        prev_ws = False
        for p in parts:
            if p[0] == "c":
                r = self.char(p[1], cased)
                if r is None:
                    continue
                if r == self.ws_run:
                    if prev_ws:
                        continue        # a run of whitespace normalises to one
                    prev_ws = True
                    out.append(r)
                    continue
                prev_ws = False
                out.append(r + self.dstar)
            elif p[0] == "*":
                prev_ws = False
                out.append(ANYC + "*")
            elif p[0] == "?":
                # one character of the normal form: one non-deleted character
                prev_ws = False
                if not hasattr(self, "_one"):
                    notd = sorted(set(range(BMP + 1)) - set(self.N.delete)
                                  - set(range(SURR[0], SURR[1] + 1)))
                    self._one = _class(notd) + self.dstar
                out.append(self._one)
            else:
                raise ValueError(p)
        if end:
            out.append("\\Z")
        return "".join(out)


def _split_key(k: str):
    parts = k.split("|")
    return parts[0], parts[1:]


def _map_items(doc, fn):
    """Apply fn(field, mods, values) -> (key, values) | None to every key of every selection map;
    None leaves the item unchanged. Returns (new_doc, number of changed items)."""
    d = copy.deepcopy(doc)
    changed = [0]

    def do_map(m):
        out = {}
        for k, v in m.items():
            field, mods = _split_key(k)
            r = fn(field, mods, v) if field == FIELD else None
            if r is None:
                if k in out:
                    raise ValueError(f"duplicate key {k}")
                out[k] = v
            else:
                nk, nv = r
                if nk in out:
                    raise ValueError(f"duplicate key {nk}")
                out[nk] = nv
                changed[0] += 1
        return out

    det = d.get("detection", {})
    for name, sel in list(det.items()):
        if name == "condition":
            continue
        if isinstance(sel, dict):
            det[name] = do_map(sel)
        elif isinstance(sel, list):
            det[name] = [do_map(x) if isinstance(x, dict) else x for x in sel]
    return d, changed[0]


def windash_everywhere(doc):
    """B1: add `windash` to every CommandLine string item without re/base64 that has a '-' or
    '/' in some value."""
    def fn(field, mods, v):
        if not set(mods) <= STRING_MODS or "windash" in mods:
            return None
        vals = v if isinstance(v, list) else [v]
        if not all(isinstance(x, str) for x in vals) or not any(("-" in x or "/" in x) for x in vals):
            return None
        new = list(mods)
        # pySigma applies modifiers in order: windash before contains/startswith/endswith
        new.insert(0, "windash")
        return "|".join([field] + new), v
    return _map_items(doc, fn)


def normalised(doc, N: Normaliser, emitter: Optional[_Emitter] = None):
    """B2/B3: the rule as evaluated on N(event) with N applied to its values, compiled into an
    equivalent rule on the raw event. In each selection map, every CommandLine string item
    becomes one regex (an alternation of its values) or, under `all`, one regex per value; the
    map's regexes are joined under one `CommandLine|re|all` key, which ANDs them like the
    separate keys did. `re` and `base64*` items and other fields are left unchanged."""
    E = emitter or _Emitter(N)
    d = copy.deepcopy(doc)
    changed = [0]

    def item_regexes(mods, v):
        vals = v if isinstance(v, list) else [v]
        cased = "cased" in mods
        start = not ({"contains", "endswith"} & set(mods))
        end = not ({"contains", "startswith"} & set(mods))
        rx = [E.value(parse_sigma_string(x), cased, start, end) for x in vals]
        if "all" in mods:
            return rx
        return [rx[0]] if len(rx) == 1 else ["(?:" + "|".join(rx) + ")"]

    def do_map(m):
        out, rxs = {}, []
        for k, v in m.items():
            field, mods = _split_key(k)
            vals = v if isinstance(v, list) else [v]
            if (field == FIELD and set(mods) <= STRING_MODS and vals
                    and all(isinstance(x, str) for x in vals)):
                rxs.extend(item_regexes(mods, v))
                changed[0] += 1
            else:
                out[k] = v
        if rxs:
            key = FIELD + ("|re|all" if len(rxs) > 1 else "|re")
            if key in out or (FIELD + "|re") in out or (FIELD + "|re|all") in out:
                raise ValueError("rule already has a CommandLine|re item in this map")
            out[key] = rxs if len(rxs) > 1 else rxs[0]
        return out

    det = d.get("detection", {})
    for name, sel in list(det.items()):
        if name == "condition":
            continue
        if isinstance(sel, dict):
            det[name] = do_map(sel)
        elif isinstance(sel, list):
            det[name] = [do_map(x) if isinstance(x, dict) else x for x in sel]
    return d, changed[0]
