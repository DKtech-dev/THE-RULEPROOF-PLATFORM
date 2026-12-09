"""Independent decision of translation equivalence (G17, R3-1 follow-up).

`portable_regex.validate` decides L(p) = L(q) with RuleProof's own regex parser for both sides,
so a construct both sides share is invisible to it (R3-1). This script decides the same
equivalence with an independent implementation: greenery (third-party regex parser and finite
automata, its own code base). In greenery, `\\s \\d \\w` are ASCII classes, as in Python
`re.ASCII`.

Scope: translations validated on all surrogate-free strings (no anchors remain). Both sides are
read as full-match languages after removing the search padding `\\A[\\s\\S]*` / `[\\s\\S]*\\Z`
(or wrapping with `[\\s\\S]*` when absent). Each side is then intersected with the
surrogate-free strings. greenery lacks `\\uXXXX`, so the original's `\\uXXXX` escapes are rewritten
to `\\x{..}`-free literal characters by a 3-line lexical step written here, not by
`portable_regex`. Outcomes:

- equivalent: decided equal;
- DIFFERENT: decided unequal (a translation error that `validate` missed);
- unsupported: greenery cannot parse it, or anchors remain;
- timeout.

  python independent_equiv.py --records universal_records.jsonl --out DIR [--limit N]
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import signal
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
sys.path.insert(0, HERE)

import yaml  # noqa: E402
from greenery import parse  # noqa: E402

from backend_check import regexes  # noqa: E402
from ruleproof import portable_regex as PR  # noqa: E402

GREENERY_META = set("\\[](){}.*+?|^$-")
GREENERY_CLASS_META = set("\\[]^-")
PAD_L, PAD_R = "\\A[\\s\\S]*", "[\\s\\S]*\\Z"
U_ESC = re.compile(r"\\u([0-9a-fA-F]{4})|\\U([0-9a-fA-F]{8})")
SURR_FREE = None


def _lit(m):
    c = chr(int(m.group(1) or m.group(2), 16))
    return re.escape(c) if c != "\n" else "\\n"


def _plain_groups(p: str) -> str:
    """'(?:' -> '(' outside character classes (greenery has no non-capturing groups; the
    language is the same)."""
    out, i, in_cls, first = [], 0, False, False
    while i < len(p):
        c = p[i]
        if c == "\\":
            d = p[i + 1:i + 2]
            # greenery only accepts escapes of its metacharacters; an escaped other ASCII
            # punctuation character is the character itself in every engine
            keep = GREENERY_CLASS_META if in_cls else GREENERY_META
            if d and ord(d) < 128 and not d.isalnum() and d not in keep:
                out.append(d)
            else:
                out.append(p[i:i + 2])
            i += 2
            first = False
            continue
        if in_cls:
            if c == "]" and not first:
                in_cls = False
            first = first and c == "^"
        elif c == "[":
            in_cls, first = True, True
        elif p.startswith("(?:", i):
            out.append("(")
            i += 3
            continue
        out.append(c)
        i += 1
    return "".join(out)


def full_form(p: str, original: bool) -> str | None:
    """A full-match pattern with the same search language, or None if anchors remain."""
    if original:
        p = U_ESC.sub(_lit, p)
    core = p
    if core.startswith(PAD_L):
        core = core[len(PAD_L):]
    else:
        core = "[\\s\\S]*" + core if not core.startswith("\\A") else None
        if core is None:
            return None
    if core.endswith(PAD_R) and not core.endswith("\\" + PAD_R):
        core = core[:-len(PAD_R)]
    else:
        core = core + "[\\s\\S]*" if not core.endswith("\\Z") else None
        if core is None:
            return None
    core = "[\\s\\S]*(?:" + core + ")[\\s\\S]*" if not (core.startswith("[\\s\\S]*")) else core
    if "\\A" in core or "\\Z" in core or "^" in core.replace("[^", ""):
        return None
    return _plain_groups(core)


def _fsm(pat):
    r"""The pattern's language over real surrogate-free code points.

    The universe is written as explicit ranges. A negated class such as [^\uD800-\uDFFF] would
    also admit greenery's out-of-alphabet symbol ("anything else"), which is not a character;
    the first version did that, and reported one DIFFERENT whose only witness used that symbol
    (a [\s\S] on one side, an explicit range ending at U+10FFFF on the other). Equality over the
    larger universe implies equality here, so earlier "equivalent" outcomes stand; DIFFERENT
    outcomes of the first version are re-decided with --recheck."""
    global SURR_FREE
    if SURR_FREE is None:
        SURR_FREE = parse("[\x00-" + chr(0xD7FF) + chr(0xE000) + "-" + chr(0x10FFFF) + "]*").to_fsm()
    return parse(pat).to_fsm() & SURR_FREE


class _TO(Exception):
    pass


def _alarm(*_):
    raise _TO()


def decide(p, q, timeout=60):
    fp, fq = full_form(p, True), full_form(q, False)
    if fp is None or fq is None:
        return "unsupported: anchors"
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(timeout)
    try:
        a, b = _fsm(fp), _fsm(fq)
        return "equivalent" if a.equivalent(b) else "DIFFERENT"
    except _TO:
        return "timeout"
    except Exception as e:  # greenery parse limits
        return "unsupported: " + type(e).__name__
    finally:
        signal.alarm(0)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--timeout", type=int, default=60)
    ap.add_argument("--recheck", help="run.log of an earlier run: re-decide only its DIFFERENT items")
    a = ap.parse_args(argv)
    only = None
    if a.recheck:
        only = {int(l.split()[0]) for l in open(a.recheck) if l.split()[1:2] == ["DIFFERENT"]}
    seen, out = set(), collections.Counter()
    diffs = 0
    n = 0
    for line in open(a.records, encoding="utf-8"):
        r = json.loads(line)
        y = (r.get("hardening") or {}).get("yaml")
        if not y:
            continue
        for _, p in regexes(yaml.safe_load(y)):
            if p in seen:
                continue
            seen.add(p)
            n += 1
            if a.limit and n > a.limit:
                break
            if only is not None and n not in only:
                continue
            try:
                q = PR.translate(p)
                ok, _ = PR.validate(p, q)
            except PR.NotPortable:
                out["not portable on all strings (skipped)"] += 1
                continue
            if ok is not True:
                out["validate rejected (skipped)"] += 1
                continue
            res = decide(p, q, a.timeout)
            out[res] += 1
            if res == "DIFFERENT":
                diffs += 1
            print(n, res, flush=True)
    os.makedirs(a.out, exist_ok=True)
    res = {"regexes": len(seen), "outcomes": dict(out),
           "independent_engine": "greenery (third-party regex parser and FSM)",
           "note": "translations validated by portable_regex on all surrogate-free strings, "
                   "re-decided by greenery on surrogate-free strings"}
    json.dump(res, open(os.path.join(a.out, "independent_equiv.json"), "w"), indent=1,
              sort_keys=True)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
