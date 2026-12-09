"""Experimental switches for ablation studies (research use only).

RULEPROOF_ABLATE is a comma-separated list of optimisations to disable: `union` (grouping of
same-field disjunctions), `trie` (prefix trie for unions of wildcard patterns), `universal`
(universal-state merging in the automaton product) and `probe` (single-member witness probe).
Each optimisation is an exact rewrite, so disabling it changes cost, never meaning. No
correctness safeguard (witness replay, budgets, abstention) can be disabled here.
"""
import os

KNOWN = frozenset({"union", "trie", "universal", "probe"})
DISABLED = frozenset(x.strip() for x in os.environ.get("RULEPROOF_ABLATE", "").split(",") if x.strip()) & KNOWN


def off(name):
    return name in DISABLED
