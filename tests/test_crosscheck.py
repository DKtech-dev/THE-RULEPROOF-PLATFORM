"""The independent cross-check of universal verdicts (experiments/robustness/exp_crosscheck.py)
must find contradictions when it is pointed at an evadable rule (so a clean corpus run means
something), and none on a rule the universal decision proves ROBUST."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "experiments", "robustness"))
sys.path.insert(0, HERE)

import random  # noqa: E402

import exp_crosscheck as xc  # noqa: E402
from ruleproof import sfa, universal as uv  # noqa: E402
from test_universal_and_hardening import MODS, profile, rule  # noqa: E402


def test_crosscheck_detects_a_known_evasion():
    r, p = rule({"CommandLine|contains": " -decode"}), profile()
    assert uv.universal_robustness(r, p, "t").verdict == uv.EVADABLE
    c, bad = xc.check_pair(r, r.doc, p, "all", 4, 10, "seed")
    assert c["commands"] > 0 and c.get("language_matcher_disagreement", 0) == 0
    assert c.get("per_command_EVADABLE", 0) > 0 and c.get("forward_misses", 0) > 0
    assert bad and all(b["replay"] == "CONFIRMED" for b in bad if "replay" in b)


def test_crosscheck_clean_on_a_robust_rule():
    r = rule({"CommandLine|contains": " "})
    p = profile([m for m in MODS if m[0] != "QuoteInsertion"])
    assert uv.universal_robustness(r, p, "t", domain="trimmed").verdict == uv.ROBUST
    c, bad = xc.check_pair(r, r.doc, p, "trimmed", 4, 10, "seed")
    assert c["commands"] > 0 and c["outputs"] > 0
    assert bad == [], bad[:3]


def test_sampler_reaches_long_constrained_languages():
    L = sfa.compact(sfa.concat(sfa.any_string(), sfa.literal("-decode"), sfa.any_string()))
    rnd = random.Random(0)
    ws = [xc.sample_word(L, rnd) for _ in range(20)]
    assert all(w is not None and "-decode" in w for w in ws)
    assert len(set(ws)) > 10
