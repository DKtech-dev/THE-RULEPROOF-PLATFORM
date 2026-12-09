#!/usr/bin/env python3
r"""Full partition of an E10 (1.0.0rc3) run, and the UNDETERMINED edits by cause.

    classify_undetermined.py ROWS.jsonl OUT.json [--markdown OUT.md]

Causes (first match wins, checked on RuleProof's own error/reason text):

  invalid-sigma      one version has no semantics under the Sigma specification (unknown
                     identifier, upper-case keyword, condition syntax, unknown or mis-cased
                     modifier, missing condition/detection, invalid logsource, nested value)
  refused-by-design  valid YAML that pySigma deploys with a meaning other than the text suggests
                     (modifier on a search-identifier name, condition reference outside pySigma's
                     identifier charset, `|all` on a single value, identifier name outside [\w.-])
  unsupported        valid Sigma outside the modelled fragment (timeframe, aggregation, IPv6 cidr,
                     field-less modifier keys, regex features, expand, YAML 1.1 ambiguity, ...)
  resource           wall-clock timeout or search budget
  scope-change       logsource scope differs (sub-split by the deployment-contract verdict)
  collection-shape   a multi-document file whose rule count changed
  other              anything else (listed in full in the JSON)

pySigma validity of both versions (`pysigma_valid`) is reported next to every cause, as evidence
independent of RuleProof for the invalid-sigma class.
"""
from __future__ import annotations

import argparse
import collections
import json
import re

INVALID = [
    ("unknown-identifier", r"unknown identifier|matches no identifier"),
    ("keyword-case", r"must be lower case"),
    ("condition-syntax", r"trailing tokens|unexpected|empty condition"),
    ("missing-condition", r"missing or non-string condition"),
    ("no-detection", r"no detection section"),
    ("invalid-logsource", r"invalid logsource"),
    ("unknown-modifier", r"unknown modifier"),
    ("modifier-case", r"modifier not in canonical lower case"),
    ("search-shape", r"search identifier requires a map or list|nested value"),
    # pySigma raises SigmaTypeError / SigmaValueError / SigmaCollectionError for these (checked
    # with pySigma 2.2.0): string modifiers on numbers, modifiers on null, base64 of a
    # wildcard value, and a document that is not a mapping.
    ("type-error", r"pySigma rejects it|modifiers on null|base64 of a wildcard|must be a mapping"),
]
BY_DESIGN = [
    ("identifier-with-modifier", r"carries a modifier"),
    ("reference-outside-pysigma-charset", r"outside pySigma"),
    ("all-on-single-value", r"all requires a value list"),
    # pySigma reaches such a name through a condition pattern (`1 of filter_*`); RuleProof
    # refuses names outside [\w.-]: a deliberate, conservative refusal, not invalid Sigma.
    ("identifier-outside-charset", r"invalid search identifier"),
]
UNSUPPORTED = [
    ("timeframe", r"timeframe"),
    ("aggregation", r"aggregation|pipe"),
    ("ipv6-cidr", r"IPv6 cidr|IPv\d cidr not modelled"),
    ("fieldless-modifier-key", r"field-less map key"),
    ("regex-feature", r"regex"),
    ("expand", r"placeholder expansion|expand"),
    ("yaml-ambiguity", r"YamlAmbiguity|YAML 1\.1"),
    ("keyword-non-string", r"keyword requires a string"),
    ("fieldref", r"fieldref"),
]
RESOURCE = [("timeout", r"timeout"), ("budget", r"budget|exceeds|limit")]


def _match(table, text):
    for name, pat in table:
        if re.search(pat, text, re.I):
            return name
    return None


def cause(row):
    if row.get("timeout"):
        return "resource", "timeout"
    coll = row.get("collection") or {}
    if coll.get("reason", "").startswith("rule count changed"):
        return "collection-shape", "rule-count-changed"
    texts = [e for e in (row.get("errors") or []) if e]
    texts += [x for k in ("lost_detections", "new_matches") for x in (row.get(k) or {}).get("reasons", [])]
    texts += [x for part in coll.get("reasons", []) for x in part]
    text = " | ".join(texts)
    for cls, table in (("invalid-sigma", INVALID), ("refused-by-design", BY_DESIGN),
                       ("unsupported", UNSUPPORTED), ("resource", RESOURCE)):
        sub = _match(table, text)
        if sub:
            return cls, sub
    if row.get("logsource_changed"):
        contract = (row.get("contract") or {}).get("verdict", "none")
        decided = contract in ("EQUIVALENT", "BROADENED", "NARROWED", "CHANGED")
        return "scope-change", ("decided-under-contract" if decided else
                                f"logic-{row.get('detection_logic', 'UNDETERMINED')}")
    if coll:
        return "other", "collection-part-reason-not-recorded"
    return "other", text[:80] or "no-reason"


def unparsable_kind(row):
    text = " ".join((row.get("unparsable") or {}).values())
    for name, pat in (("duplicate-key", r"duplicate YAML key"), ("no-rule-document", r"no rule document"),
                      ("yaml-scanner", r"ScannerError"), ("yaml-parser", r"ParserError"),
                      ("yaml-other", r"YAMLError|ConstructorError|ComposerError")):
        if re.search(pat, text):
            return name
    return "other"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rows")
    ap.add_argument("out")
    ap.add_argument("--markdown")
    a = ap.parse_args()
    raw = [json.loads(line) for line in open(a.rows)]
    run = [r for r in raw if r.get("kind") == "run"]
    rows = [r for r in raw if r.get("kind") != "run"]
    part = collections.Counter()
    verdicts = collections.Counter()
    unparsable = collections.Counter()
    und = collections.Counter()
    und_pysigma = collections.Counter()
    examples = collections.defaultdict(list)
    for r in rows:
        out = r.get("outcome")
        part[out] += 1
        if out == "unparsable":
            unparsable[unparsable_kind(r)] += 1
        if out != "detection-changed":
            continue
        verdicts[r["verdict"]] += 1
        if r["verdict"] != "UNDETERMINED":
            continue
        cls, sub = cause(r)
        und[(cls, sub)] += 1
        pv = r.get("pysigma_valid") or [None, None]
        und_pysigma[(cls, "both-valid" if all(pv) else "pysigma-rejects-one-or-both")] += 1
        if len(examples[(cls, sub)]) < 3:
            examples[(cls, sub)].append(f"{r['commit'][:10]} {r['path']}")
    by_class = collections.Counter()
    for (cls, _), n in und.items():
        by_class[cls] += n
    res = {
        "run": run,
        "partition": dict(part),
        "unparsable": dict(unparsable),
        "verdicts": dict(verdicts),
        "undetermined_by_class": dict(by_class.most_common()),
        "undetermined_by_cause": {f"{c}/{s}": n for (c, s), n in und.most_common()},
        "undetermined_pysigma": {f"{c}/{s}": n for (c, s), n in sorted(und_pysigma.items())},
        "examples": {f"{c}/{s}": v for (c, s), v in examples.items()},
    }
    json.dump(res, open(a.out, "w"), indent=1)
    if a.markdown:
        decided = sum(v for k, v in verdicts.items() if k != "UNDETERMINED")
        total = sum(verdicts.values())
        semantic = total - by_class.get("invalid-sigma", 0)
        lines = ["# E10 (1.0.0rc3) pair partition and undetermined causes", "",
                 f"Source: `{a.rows}` (" + ", ".join(
                     f"RuleProof `{x.get('ruleproof_commit', '?')[:7]}`" for x in run) + ").", "",
                 "## Partition of all pairs", "", "| Outcome | Pairs |", "|---|---:|"]
        lines += [f"| {k} | {v:,} |" for k, v in part.most_common()]
        lines += ["", "Unparsable by kind: " + ", ".join(f"{k} {v}" for k, v in unparsable.most_common()), "",
                  "## Detection edits by verdict", "", "| Verdict | Pairs |", "|---|---:|"]
        lines += [f"| {k} | {v:,} |" for k, v in verdicts.most_common()]
        lines += ["", f"Decided: {decided:,} of {total:,} ({decided / total:.1%}). Excluding edits where "
                  f"one version is invalid Sigma: {decided:,} of {semantic:,} ({decided / semantic:.1%}).", "",
                  "## UNDETERMINED by class", "", "| Class | Pairs | pySigma accepts both | pySigma rejects ≥1 |",
                  "|---|---:|---:|---:|"]
        for cls, n in by_class.most_common():
            lines.append(f"| {cls} | {n:,} | {und_pysigma.get((cls, 'both-valid'), 0):,} | "
                         f"{und_pysigma.get((cls, 'pysigma-rejects-one-or-both'), 0):,} |")
        lines += ["", "## UNDETERMINED by cause", "", "| Class / cause | Pairs | Example |", "|---|---:|---|"]
        for (c, s), n in und.most_common():
            lines.append(f"| {c} / {s} | {n:,} | `{examples[(c, s)][0]}` |")
        open(a.markdown, "w").write("\n".join(lines) + "\n")
    print(json.dumps({k: res[k] for k in ("partition", "verdicts", "undetermined_by_class")}, indent=1))


if __name__ == "__main__":
    main()
