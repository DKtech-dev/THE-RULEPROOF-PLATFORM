"""End-to-end check of certified hardening on obfuscated *real* attack commands.

Research extension. Independent of the automata used for the proofs: obfuscations are drawn
from the exact per-command closure of ArgFuscator's generator, each one is replayed by the
independent re-implementation (``independent/argfuscator-replay``), and detection is decided by
RuleProof's matcher (Python regular expressions over the event), for

* the original SigmaHQ rule, and
* the hardened rule emitted by ``exp_universal.py`` (proved P1 and P3).

Population: every AMIDES attack event that the original rule matches and whose command line
invokes the tool the rule was hardened for; ``--samples`` random generator outputs per event and
profile (built forwards through the exact per-stage images, plus a few random words of the
closure), and the evasion witness of the exact per-command decision when there is one.

Usage:
    python exp_recall.py --records data/universal_records.jsonl \
        --attacks data/amides_matches.json --models $EXT/argfuscator/models --out data/
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import random
import sys
from collections import Counter

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))

from ruleproof import argfuscator as af, matcher, robustness as rb, sfa, sigma  # noqa: E402
from argfuscator_profiles import executable_of  # noqa: E402
from exp_crosscheck import forward_outputs  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "af_replay", os.path.join(ROOT, "independent", "argfuscator-replay", "replay.py"))
replay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(replay)


def replayed(profile, c, x):
    trace = profile.explain(c, x)
    if trace is None:
        return False
    doc = {"command": c, "witness": x, "trace": trace,
           "model": profile.replay_model()}
    ok, _ = replay.check(doc)
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--attacks", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--modifiers", choices=("all", "six", "regular"), default="all",
                    help="all: the ten modifiers; six: without Regex, ReorderArgs, Shorthands and "
                         "UrlTransformer (the previous model); regular: CharacterInsertion, "
                         "OptionCharSubstitution, QuoteInsertion and RandomCase only")
    ap.add_argument("--rules", required=True, help="SigmaHQ process_creation directory")
    ap.add_argument("--out", required=True)
    ap.add_argument("--samples", type=int, default=40)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    af.set_enabled(a.modifiers)
    rnd = random.Random(a.seed)
    models = af.load_models(a.models)
    attacks = [r["event"] for r in json.load(open(a.attacks, encoding="utf-8")) if r["event"].get("CommandLine")]
    attacks = [{k: v for k, v in ev.items() if not k.startswith("_")} for ev in attacks]
    paths = {}
    for dp, _, names in os.walk(a.rules):
        for n in names:
            paths[n] = os.path.join(dp, n)
    recs = [json.loads(l) for l in open(a.records, encoding="utf-8")]
    out = []
    tot = Counter()
    for r in recs:
        h = r.get("hardening")
        if not h or not (h.get("p1") is True and h.get("p3") is True) or not h.get("yaml"):
            continue
        docs = [d for d in yaml.safe_load_all(open(paths[r["rule"]], encoding="utf-8")) if isinstance(d, dict)]
        rules = [x for x in (sigma.compile_rule(d) for d in sigma.expand_collection(docs))
                 if not x.error and (x.title or "") == r["title"]]
        if not rules:
            continue
        orig = rules[0]
        hard = yaml.safe_load(h["yaml"])
        tool = r["tool"]
        for ev in attacks:
            exe = executable_of(ev["CommandLine"])
            if (exe[:-4] if exe.endswith(".exe") else exe) != tool:
                continue
            try:
                if matcher.evaluate(orig.doc, ev) is not True:
                    continue
            except Exception:
                continue
            c = ev["CommandLine"]
            row = {"rule": r["rule"], "tool": tool, "command": c, "samples": 0, "replayed": 0,
                   "original_detects": 0, "hardened_detects": 0, "witness": None}
            assert matcher.evaluate(hard, ev) is True, ("P1 violated on a real event", r["rule"], c)
            for p in models[tool]:
                try:
                    clo, _ = p.closure_sound(c)    # samples are replayed below
                except af.OutOfDomain:
                    continue
                xs = []
                res = rb.robustness(orig, ev, p)
                if res.verdict == rb.EVADABLE:
                    xs.append(res.witness)
                    row["witness"] = res.witness
                # generator outputs built forwards through the exact per-stage images, plus a
                # few random words of the closure (a random walk often finds none)
                xs.extend(forward_outputs(p, c, rnd, a.samples))
                for _ in range(max(1, a.samples // 4)):
                    x = sfa.random_word(clo, rnd, max_len=2 * len(c) + 64)
                    if x is not None:
                        xs.append(x)
                for x in xs:
                    if not replayed(p, c, x):
                        continue
                    row["replayed"] += 1
                    e2 = dict(ev, CommandLine=x)
                    row["original_detects"] += matcher.evaluate(orig.doc, e2) is True
                    hd = matcher.evaluate(hard, e2) is True
                    row["hardened_detects"] += hd
                    if not hd:
                        row.setdefault("hardened_misses", []).append(x)
                row["samples"] += len(xs)
            if row["replayed"]:
                out.append(row)
                for k in ("samples", "replayed", "original_detects", "hardened_detects"):
                    tot[k] += row[k]
                tot["events"] += 1
                tot["events_with_original_miss"] += row["original_detects"] < row["replayed"]
                tot["events_with_hardened_miss"] += row["hardened_detects"] < row["replayed"]
    s = dict(tot)
    s["rules"] = len({x["rule"] for x in out})
    s["original_recall"] = round(tot["original_detects"] / tot["replayed"], 4) if tot["replayed"] else None
    s["hardened_recall"] = round(tot["hardened_detects"] / tot["replayed"], 4) if tot["replayed"] else None
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "recall_records.json"), "w", encoding="utf-8") as fh:
        json.dump({"summary": s, "records": out}, fh, indent=1, ensure_ascii=False)
    with open(os.path.join(a.out, "recall_summary.json"), "w", encoding="utf-8") as fh:
        json.dump(s, fh, indent=2)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
