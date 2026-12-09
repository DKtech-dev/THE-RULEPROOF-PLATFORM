"""Repository-wide semantic overlap: duplicate and subsumed rules.

Rule A is subsumed by rule B when every event A matches is also matched by B (A ∧ ¬B is
unsatisfiable) in the same logsource scope. Two rules subsuming each other are semantic
duplicates, however differently they are written.

Comparing every pair with the solver would be quadratic in solver calls. Each rule instead gets
one witness event, replayed through the independent matcher. If A's witness does not match B,
then A ⊄ B is established by that event alone, without the solver. Only pairs that survive this
filter are decided by the solver, and every SAT answer is again replayed.
"""
from __future__ import annotations

import json
from time import monotonic

from . import clear_caches, matcher
from .logic import And, Not
from .semantics import SCALAR, require_profile
from .solver import Budget, SAT, UNSAT, solve


LEVELS = ("informational", "low", "medium", "high", "critical")


def classify(rule_level, by_level, mutual):
    """duplicate: same events. redundant: the other rule always alerts at an equal or higher
    level, so this rule never adds an alert. refinement: the other rule is broader and lower
    level, the usual pattern of a specific rule escalating severity. subsumed: levels unknown."""
    if mutual:
        return "duplicate"
    if rule_level in LEVELS and by_level in LEVELS:
        return "redundant" if LEVELS.index(by_level) >= LEVELS.index(rule_level) else "refinement"
    return "subsumed"


def _scope(rule):
    return json.dumps(rule.scope, sort_keys=True, default=str)


def _budget(cfg, seconds):
    return Budget(cfg.get("max_nodes", 200_000), cfg.get("max_product_states", 50_000),
                  deadline=monotonic() + seconds, semantic_profile=cfg.get("semantic_profile", SCALAR))


def overlap(rules, cfg=None, *, pair_seconds=2.0, progress=None):
    """Return {"findings": [...], "stats": {...}} for one collection of compiled rules."""
    cfg = dict(cfg or {})
    profile = require_profile(cfg.get("semantic_profile", SCALAR))
    stats = {"rules": 0, "scopes": 0, "skipped": {}, "pairs": 0, "refuted_by_witness": 0,
             "solver_pairs": 0, "proven_subsumed": 0, "refuted_by_solver": 0, "undetermined": 0}
    skipped = stats["skipped"]
    scopes, witnesses = {}, {}
    unique, seen = [], set()
    for rule in rules:                      # the same file given twice is one rule, not a duplicate
        key = (rule.path, json.dumps(rule.doc, sort_keys=True, default=str))
        if key not in seen:
            seen.add(key)
            unique.append(rule)
    order = {id(rule): i for i, rule in enumerate(unique)}
    filtered, filter_all = _filtered_rules(unique)
    for rule in unique:
        stats["rules"] += 1
        if not rule.ok:
            skipped["unsupported"] = skipped.get("unsupported", 0) + 1
            continue
        if stats["rules"] % 100 == 0:
            clear_caches(matcher_patterns=False)
        result = solve(rule.formula, _budget(cfg, pair_seconds))
        if result.status != SAT or result.witness is None:
            reason = "unsatisfiable" if result.status == UNSAT else "undetermined"
            skipped[reason] = skipped.get(reason, 0) + 1
            continue
        if matcher.evaluate(rule.doc, result.witness, semantic_profile=profile) is not True:
            skipped["witness not replayed"] = skipped.get("witness not replayed", 0) + 1
            continue
        witnesses[id(rule)] = result.witness
        scopes.setdefault(_scope(rule), []).append(rule)
    stats["scopes"] = len(scopes)
    subsumed, undetermined = {}, []
    for members in scopes.values():
        for a in members:
            for b in members:
                if a is b:
                    continue
                stats["pairs"] += 1
                if matcher.evaluate(b.doc, witnesses[id(a)], semantic_profile=profile) is False:
                    stats["refuted_by_witness"] += 1
                    continue
                stats["solver_pairs"] += 1
                result = solve(And(a.formula, Not(b.formula)), _budget(cfg, pair_seconds))
                if result.status == UNSAT:
                    stats["proven_subsumed"] += 1
                    subsumed[(id(a), id(b))] = (a, b)
                elif (result.status == SAT and result.witness is not None
                      and matcher.evaluate(a.doc, result.witness, semantic_profile=profile) is True
                      and matcher.evaluate(b.doc, result.witness, semantic_profile=profile) is False):
                    stats["refuted_by_solver"] += 1
                else:
                    stats["undetermined"] += 1
                    undetermined.append({"rule": a.path, "by": b.path, "reason": "; ".join(result.reasons) or result.status})
                if stats["solver_pairs"] % 200 == 0:
                    clear_caches(matcher_patterns=False)
        if progress:
            progress(stats)
    findings = []
    for (ia, ib), (a, b) in sorted(subsumed.items(), key=lambda kv: (kv[1][0].path, kv[1][1].path)):
        mutual = (ib, ia) in subsumed
        touched = [r for r in (a, b) if filter_all or r.rid in filtered or r.title in filtered
                   or r.doc.get("name") in filtered]
        if touched:
            stats["undetermined"] += 1
            undetermined.append({"rule": a.path, "by": b.path,
                                 "reason": "a Sigma filter in the input modifies " + touched[0].path})
            continue
        if mutual and order[id(a)] > order[id(b)]:
            continue                                   # report each duplicate pair once
        findings.append({
            "kind": classify(a.doc.get("level"), b.doc.get("level"), mutual),
            "rule": {"path": a.path, "title": a.title, "id": a.rid, "level": a.doc.get("level")},
            "by": {"path": b.path, "title": b.title, "id": b.rid, "level": b.doc.get("level")},
            "logsource": a.logsource,
            "status": "PROVEN",
            "meaning": ("the two rules match exactly the same events" if mutual else
                        "every event the rule matches is also matched by the other rule"),
        })
    return {"semantic_profile": profile, "findings": findings, "undetermined_pairs": undetermined[:200],
            "stats": stats}


def _filtered_rules(rules):
    """Rule ids and names that a Sigma filter document in the input modifies. A filter without a
    rule list (or with one RuleProof cannot read) is taken to modify every rule."""
    names, everything = set(), False
    for rule in rules:
        spec = rule.doc.get("filter") if isinstance(rule.doc, dict) else None
        if spec is None:
            continue
        targets = spec.get("rules") if isinstance(spec, dict) else None
        if isinstance(targets, str):
            targets = [targets]
        if not isinstance(targets, list) or not targets or not all(isinstance(t, str) for t in targets):
            everything = True
        else:
            names.update(targets)
    return names, everything


def attach_certificates(findings, *, semantic_profile=SCALAR, seconds=30.0):
    """Export and independently verify a subsumption certificate for each finding, in place."""
    from . import certificate as CERT
    from .limits import WallTimeout, wall_limit
    for finding in findings:
        pairs = [(finding["rule"]["path"], finding["by"]["path"])]
        if finding["kind"] == "duplicate":
            pairs.append((finding["by"]["path"], finding["rule"]["path"]))
        status = []
        for pair in pairs:
            try:
                with wall_limit(seconds):
                    proof = CERT.certify(list(pair), "subsumes", semantic_profile=semantic_profile)
                    CERT.verify(json.loads(CERT.serialize(proof)), list(pair), semantic_profile=semantic_profile,
                                claim="subsumes")
                status.append({"verified": True, "schema": proof["schema"]})
            except WallTimeout:
                status.append({"verified": False, "reason": "certificate timeout"})
            except (CERT.CertificateError, OSError, RecursionError) as exc:
                status.append({"verified": False, "reason": str(exc)})
        finding["certificate"] = status
