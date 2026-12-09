"""Backend semantics of emitted (hardened) rules, within a declared scope (gate G17).

Scope: what can be checked without running Splunk, Elasticsearch or Microsoft Sentinel.
1. pySigma conversion of every hardened rule with the Splunk (SPL), Elasticsearch (Lucene),
   Kusto (KQL) and SQLite backends: success, error, and whether each regex reaches the query
   unchanged (pySigma passes |re values through without dialect translation).
2. Regex dialects, executed: every |re value is compiled and run with Python's `re` (the
   reference: RuleProof's matcher semantics), PCRE2 (the engine family of Splunk's `regex`
   command) and RE2 (the engine of KQL `matches regex`). Sample strings: random members of
   the regex's search language (RuleProof automaton), single-character mutations of them, and
   each with a trailing newline (the PCRE `\\Z` difference). Disagreements are counted per
   engine. Lucene's RegExp engine is not available here; its dialect is not tested.

3. The same checks on the *portable translation* of every regex (src/ruleproof/portable_regex):
   Python-only escapes rewritten, translation validated by two automaton inclusions under
   RuleProof's semantics (on all command lines, or with a ``$`` for ``\\Z`` only on the
   trimmed domain, where no command line ends in a newline). Unvalidated translations are
   counted and not used.

Only counts and feature tallies are written (no rule text).

  python backend_check.py --records OUT/universal/universal_records.jsonl --out DIR
(needs pySigma + backends, google-re2 and pcre2; run inside a venv that has them)
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))

import yaml  # noqa: E402

from ruleproof import portable_regex as PR  # noqa: E402
from ruleproof import sfa  # noqa: E402
from ruleproof.charset import CharSet  # noqa: E402
from ruleproof.regex import build_nfa, parse_regex  # noqa: E402


def backends():
    out = {}
    try:
        from sigma.backends.splunk import SplunkBackend
        out["splunk"] = SplunkBackend()
    except Exception as e:  # pragma: no cover
        out["splunk"] = e
    try:
        from sigma.backends.elasticsearch import LuceneBackend
        out["lucene"] = LuceneBackend()
    except Exception as e:  # pragma: no cover
        out["lucene"] = e
    try:
        from sigma.backends.kusto import KustoBackend
        try:
            from sigma.pipelines.microsoftxdr import microsoft_xdr_pipeline
            out["kusto"] = KustoBackend(processing_pipeline=microsoft_xdr_pipeline())
        except Exception:
            out["kusto"] = KustoBackend()
    except Exception as e:  # pragma: no cover
        out["kusto"] = e
    try:
        from sigma.backends.sqlite import sqliteBackend
        out["sqlite"] = sqliteBackend()
    except Exception as e:  # pragma: no cover
        out["sqlite"] = e
    return out


def regexes(doc):
    out = []
    for name, sel in (doc.get("detection") or {}).items():
        items = sel if isinstance(sel, list) else [sel]
        for it in items:
            if not isinstance(it, dict):
                continue
            for k, v in it.items():
                if "|re" in k:
                    for x in (v if isinstance(v, list) else [v]):
                        out.append((k, str(x)))
    return out


FEATURES = {
    "\\A": re.compile(r"\\A"), "\\Z": re.compile(r"\\Z"), "\\u": re.compile(r"\\u[0-9a-fA-F]{4}"),
    "\\x": re.compile(r"\\x[0-9a-fA-F]{2}"), "[\\s\\S]": re.compile(r"\[\\s\\S\]"),
    "(?i)": re.compile(r"\(\?i\)"), "(?:": re.compile(r"\(\?:"),
}


def samples(pat, rnd, n=60):
    try:
        m = sfa.from_rp_nfa(build_nfa(("cat", [("rep", ("set", CharSet.any()), 0, None),
                                               parse_regex(pat),
                                               ("rep", ("set", CharSet.any()), 0, None)])))
    except Exception:
        m = None
    out = []
    if m is not None:
        for _ in range(n):
            w = sfa.random_word(m, rnd, max_len=120)
            if w is not None:
                out.append(w)
    muts = []
    for w in out:
        if not w:
            continue
        i = rnd.randrange(len(w))
        muts.append(w[:i] + w[i + 1:])
        muts.append(w[:i] + rnd.choice("aZ09 -/\\\"^ßİ") + w[i:])
    base = out + muts + ["", "a", "-", " "]
    allw = base + [w + "\n" for w in base]
    # UTF-8 event text has no surrogate code points (the declared scope of the translation)
    return [w for w in allw if not _SURR.search(w)]


_SURR = re.compile("[\ud800-\udfff]")


def engines():
    E = {"python": lambda p: re.compile(p, re.ASCII)}
    try:
        import re2
        E["re2"] = lambda p: re2.compile(p)
    except Exception:
        pass
    try:
        import pcre2
        E["pcre2"] = lambda p: pcre2.compile(p)
    except Exception:
        pass
    return E


def _search(c, s):
    m = c.search(s)
    return m is not None and m is not False


def translate_doc(doc):
    return PR.translate_rule(doc)


def check_regex(p, ref_p, E, rnd, tag, C, trimmed_only=False):
    """Compile p in every engine; compare each engine on p with Python on ref_p."""
    compiled = {}
    for en, mk in E.items():
        try:
            compiled[en] = mk(p)
            C["compiled"][(tag, en)] += 1
        except Exception as e:
            C["comp_err"][f"{tag}:{en}: {_msg(e)}"] += 1
    try:
        ref = re.compile(ref_p, re.ASCII)   # RuleProof's documented reference dialect
    except Exception:
        return
    try:
        auto = PR._lang(ref_p)
    except Exception:
        auto = None
    for s in samples(ref_p, rnd):
        if trimmed_only and (s != s.strip() or not s):
            continue
        r = _search(ref, s)
        if auto is not None and tag == "emitted":
            C["ref_vs_automaton"]["agree" if auto.accepts(s) == r else "DISAGREE"] += 1
        for en, c in compiled.items():
            C["tested"][(tag, en)] += 1
            try:
                got = _search(c, s)
            except Exception as e:
                C["engine_exceptions"][f"{tag}:{en}: {type(e).__name__}"] += 1
                got = None
            if got != r:
                C["dis"][(tag, en)] += 1
                C["dis_kinds"][(tag, en, "trailing newline" if s.endswith("\n") else "other",
                                "ref match" if r else "ref no match")] += 1


def _msg(e):
    """Exception type and message up to the first quote: no rule-derived regex text."""
    m = str(e).split("'")[0].split('"')[0]
    return f"{type(e).__name__}: {m[:70].strip()}"


def convert(B, y, tag, C):
    try:
        from sigma.collection import SigmaCollection
        coll = SigmaCollection.from_yaml(y)
    except Exception as e:
        C["conv_err"][f"{tag}:parse: {_msg(e)}"] += 1
        return
    for name, be in B.items():
        if isinstance(be, Exception):
            C["conv_err"][f"{tag}:{name}: backend unavailable"] += 1
            continue
        try:
            be.convert(coll)
            C["conv"][(tag, name)] += 1
        except Exception as e:
            C["conv_err"][f"{tag}:{name}: {_msg(e)}"] += 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=20261205)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args(argv)
    rnd = random.Random(a.seed)
    B = backends()
    E = engines()
    C = collections.defaultdict(collections.Counter)
    rules = nre = 0
    rules_translated = 0
    for line in open(a.records, encoding="utf-8"):
        r = json.loads(line)
        y = (r.get("hardening") or {}).get("yaml")
        if not y:
            continue
        rules += 1
        if a.limit and rules > a.limit:
            break
        doc = yaml.safe_load(y)
        res = regexes(doc)
        convert(B, y, "emitted", C)
        for _, p in res:
            nre += 1
            for f, rx in FEATURES.items():
                if rx.search(p):
                    C["feat"][f] += 1
            check_regex(p, p, E, rnd, "emitted", C)
        nd, outcomes, doms = translate_doc(doc)
        for o in outcomes:
            C["translation"][o] += 1
        if nd is None:
            continue
        rules_translated += 1
        convert(B, yaml.safe_dump(nd, allow_unicode=True, sort_keys=False), "portable", C)
        tres = regexes(nd)
        for (_, p), (_, q), dom in zip(res, tres, doms):
            check_regex(q, p, E, rnd, "portable", C, trimmed_only=(dom == "trimmed"))
    J = lambda c: {(" | ".join(k) if isinstance(k, tuple) else k): v for k, v in c.items()}
    summary = {
        "hardened_rules": rules if not a.limit else min(rules, a.limit), "regexes": nre,
        "rules_fully_translated": rules_translated,
        "translation_outcomes": dict(C["translation"]),
        "reference_python_ascii_vs_ruleproof_automaton": dict(C["ref_vs_automaton"]),
        "regex_features_emitted": dict(C["feat"]),
        "pysigma_converted": J(C["conv"]), "pysigma_errors": J(C["conv_err"]),
        "engine_compiled": J(C["compiled"]), "engine_compile_errors": J(C["comp_err"]),
        "engine_tested_strings": J(C["tested"]),
        "engine_exceptions_on_samples": dict(C["engine_exceptions"]),
        "engine_disagreements_vs_python_on_emitted": J(C["dis"]),
        "disagreement_kinds": J(C["dis_kinds"]),
        "note": ("'emitted' = regexes as obf_repair writes them; 'portable' = validated "
                 "translation, compared with Python re on the emitted regex (trimmed-domain "
                 "translations only on trimmed sample strings). Lucene's regex engine was not "
                 "executed. Samples: random words of the regex's search language, mutations, and "
                 "trailing-newline variants."),
    }
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "backend_check.json"), "w") as fh:
        json.dump(summary, fh, indent=1, sort_keys=True)
    print(json.dumps(summary, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
