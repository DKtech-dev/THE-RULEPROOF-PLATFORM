"""Evidence-based repair review.

A repair is reviewed as a set of candidates rather than a single accepted rewrite. Every
candidate must pass three whole-rule proofs, independent of how it is written:

  P1 preservation    Rule_old ∧ ¬Rule_new is UNSAT: no detection is lost.
  P2 confinement     Rule_new ∧ ¬Shadow_old is UNSAT: every new alert is an event the original
                     selection describes and only an exclusion suppressed.
  P3 effect          Rule_new ∧ ¬Rule_old has a replayed witness.

Each proven candidate is then measured separately for defensive benefit (catalogue evasion
levels before and after, replay of the original evasion witnesses) and for benign impact on
chronologically separated splits. Candidates are built from the training split only, the
recommendation uses the validation split only, and the held-out test split is reported
without influencing the choice. The review abstains when no candidate is proven, when no
proven candidate closes a catalogued evasion, or when the measured alert-rate bound exceeds
the configured policy. Nothing is written without an explicit analyst choice.
"""
from __future__ import annotations

import copy
import math
from difflib import unified_diff

from . import analyses, matcher
from .logic import And, Not, atoms
from .profiles import LEVELS, ProfileError, profile_for
from .sigma import compile_rule, compile_value, dump_rule
from .solver import SAT, UNKNOWN, UNSAT, solve
from .structure import UnsupportedStructure, exclusion_only_ids, render, shadow_formula

RANK = {level: index for index, level in enumerate(LEVELS)}
NO_WITNESS = len(LEVELS)


# --------------------------------------------------------------------------- statistics
def _log_binom_cdf(k, n, p):
    if p <= 0:
        return 0.0
    if p >= 1:
        return -math.inf if k < n else 0.0
    terms = [math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1)
             + i * math.log(p) + (n - i) * math.log1p(-p) for i in range(k + 1)]
    peak = max(terms)
    return peak + math.log(sum(math.exp(t - peak) for t in terms))


def rate_upper_bound(k, n, confidence=0.95):
    """One-sided Clopper-Pearson upper bound on a rate after k events in n trials."""
    if n <= 0:
        return None
    if k >= n:
        return 1.0
    target = math.log(1 - confidence)
    low, high = k / n, 1.0
    for _ in range(80):
        mid = (low + high) / 2
        if _log_binom_cdf(k, n, mid) > target:
            low = mid
        else:
            high = mid
    return high


# --------------------------------------------------------------------------- telemetry splits
def split_events(events, fractions=(0.5, 0.25, 0.25), time_field="UtcTime"):
    """Order events by time (stable; events without the field keep file order at the end)
    and cut them into consecutive train, validation and test slices."""
    if len(fractions) != 3 or any(f < 0 for f in fractions) or abs(sum(fractions) - 1) > 1e-9:
        raise ValueError("split fractions must be three nonnegative numbers summing to 1")
    indexed = list(enumerate(events))
    indexed.sort(key=lambda pair: (not isinstance(pair[1].get(time_field), str),
                                   str(pair[1].get(time_field) or ""), pair[0]))
    ordered = [event for _, event in indexed]
    first = int(len(ordered) * fractions[0])
    second = first + int(len(ordered) * fractions[1])
    return ordered[:first], ordered[first:second], ordered[second:]


def benign_impact(rule_doc, candidate_doc, events, semantic_profile):
    counts = dict(events=len(events), originally_suppressed=0, suppression_kept=0,
                  new_alerts=0, original_alerts=0, undecided=0)
    for event in events:
        old = matcher.evaluate(rule_doc, event, semantic_profile=semantic_profile)
        new = matcher.evaluate(candidate_doc, event, semantic_profile=semantic_profile)
        if old is None or new is None:
            counts["undecided"] += 1
            continue
        if old:
            counts["original_alerts"] += 1
            continue
        if new:
            counts["new_alerts"] += 1
        if matcher.evaluate(rule_doc, event, shadow=True, semantic_profile=semantic_profile) is True:
            counts["originally_suppressed"] += 1
            counts["suppression_kept"] += new is False
    n = counts["originally_suppressed"]
    counts["new_alert_rate_upper_95"] = rate_upper_bound(counts["new_alerts"], n) if n else None
    return counts


# --------------------------------------------------------------------------- proofs
def prove(rule, candidate, cfg):
    """P1-P3 as whole-rule queries with replayed witnesses."""
    profile = analyses._profile(cfg)
    out = {"preservation": UNKNOWN, "confinement": UNKNOWN, "effect": UNKNOWN}
    if not candidate.ok:
        out["why"] = candidate.error
        return out
    if rule.scope != candidate.scope:
        out["why"] = "candidate changes the logsource"
        return out
    if any(a.kind == "unsup" for a in (*atoms(rule.formula), *atoms(candidate.formula))):
        out["why"] = "rule contains unsupported predicates"
        return out
    lost = analyses.subsumes(rule, candidate, cfg)
    out["preservation"] = lost.status
    try:
        shadow = shadow_formula(rule)
    except (UnsupportedStructure, RecursionError) as exc:
        out["why"] = str(exc)
        return out

    def confined(event):
        new = matcher.evaluate(candidate.doc, event, semantic_profile=profile)
        old_shadow = matcher.evaluate(rule.doc, event, shadow=True, semantic_profile=profile)
        return None if new is None or old_shadow is None else new is True and old_shadow is False

    outside = analyses._validated(solve(And(candidate.formula, Not(shadow)), analyses._budget(cfg)), confined, cfg)
    out["confinement"] = outside.status
    gained = analyses.subsumes(candidate, rule, cfg)
    out["effect"] = gained.status
    if gained.status == SAT:
        out["new_alert_example"] = gained.witness
    if lost.status == SAT:
        out["lost_detection_example"] = lost.witness
    if outside.status == SAT:
        out["outside_scope_example"] = outside.witness
    out["proven"] = lost.status == UNSAT and outside.status == UNSAT and gained.status == SAT
    return out


# --------------------------------------------------------------------------- candidates
def _anchor_candidate(rule):
    doc = copy.deepcopy(rule.doc)
    det = doc["detection"]
    changes = []
    for ident in sorted(exclusion_only_ids(rule)):
        maps = det[ident] if isinstance(det[ident], list) else [det[ident]]
        for m in maps:
            if not isinstance(m, dict):
                continue
            items = list(m.items())
            renamed = {}
            for key, value in items:
                new_key = analyses._anchor_key(str(key), value) if isinstance(key, str) else None
                if new_key and new_key not in m and new_key not in renamed.values():
                    renamed[key] = new_key
            if renamed:
                m.clear()
                for key, value in items:
                    m[renamed.get(key, key)] = value
                changes.extend({"identifier": ident, "from": k, "to": v} for k, v in renamed.items())
    return (doc, changes) if changes else None


def _class_fields(prof, level):
    spec = prof["levels"][level] or {}
    for cls, fields in (prof.get("fields") or {}).items():
        allowed = spec.get(cls)
        if cls != "integrity" and allowed:
            values = [v for name in allowed for v in prof["sets"][name]]
            for field in fields:
                yield field, values


def _carve_condition(ast, carved):
    kind = ast[0]
    if kind == "not":
        parts = ast[1][1] if ast[1][0] == "or" else [ast[1]]
        rewritten = []
        for part in parts:
            names = sorted({carved[i] for i in _ids(part) if i in carved})
            rewritten.append(("or", [("not", part)] + [("id", n) for n in names]) if names else ("not", part))
        return rewritten[0] if len(rewritten) == 1 else ("and", rewritten)
    if kind in ("and", "or"):
        return (kind, [_carve_condition(x, carved) for x in ast[1]])
    if kind in ("true", "false"):
        raise ValueError("condition contains a constant from an unsatisfiable quantifier")
    return ast


def _ids(ast):
    if ast[0] == "id":
        return {ast[1]}
    if ast[0] == "not":
        return _ids(ast[1])
    if ast[0] in ("and", "or"):
        return set().union(*(_ids(x) for x in ast[1]))
    return set()


def _carve_candidate(rule, base, prof, cfg, base_doc=None, keep=frozenset()):
    """Remove the catalogued, known-abusable values from each exclusion that a catalogue
    witness used, instead of narrowing the exclusion to observed values. Values in `keep`,
    (field, value) pairs whose benign activity was observed in training, stay excluded."""
    doc = copy.deepcopy(base_doc or rule.doc)
    det = doc["detection"]
    excl = exclusion_only_ids(rule)
    carved, changes = {}, []
    for branch in base.get("branches", []):
        level = branch.get("witnessed_level")
        if level not in ("FREE", "UNPRIV"):
            continue
        for ident in branch["identifiers"]:
            if ident not in excl or ident in carved:
                continue
            maps = det[ident] if isinstance(det[ident], list) else [det[ident]]
            used = {str(k).split("|")[0] for m in maps if isinstance(m, dict) for k in m}
            carve_maps = []
            for field, values in _class_fields(prof, level):
                if field not in used:
                    continue
                hits = []
                for value in values:
                    if (field, value) in keep:
                        continue
                    query = And(compile_value(field, [], value, f"{field} (catalogue)"), rule.ids[ident])
                    if solve(query, analyses._budget(cfg)).status != UNSAT:
                        hits.append(value)
                if hits:
                    carve_maps.append({field: hits})
            if carve_maps:
                name = f"{ident}_rp_abusable"
                while name in det:
                    name += "_"
                det[name] = carve_maps if len(carve_maps) > 1 else carve_maps[0]
                carved[ident] = name
                changes.append({"identifier": ident, "carve_out": name, "level": level,
                                "values": sum(len(next(iter(m.values()))) for m in carve_maps)})
    if not carved:
        return None
    det["condition"] = render(_carve_condition(rule.cond_ast, carved))
    return doc, changes


def _observed_catalogue_values(rule, train, prof, semantic_profile):
    """Catalogue (field, value) pairs that match a benign training event the rule suppresses."""
    observed = set()
    suppressed = [e for e in train if matcher.evaluate(rule.doc, e, semantic_profile=semantic_profile) is False
                  and matcher.evaluate(rule.doc, e, shadow=True, semantic_profile=semantic_profile) is True]
    for level in EXPOSURE_LEVELS:
        for field, values in _class_fields(prof, level):
            for value in values:
                if any(matcher._safe_search(e, {field: value}, semantic_profile=semantic_profile) for e in suppressed):
                    observed.add((field, value))
    return frozenset(observed)


def _levels(result):
    """Branch label -> rank of its lowest catalogue witness, NO_WITNESS when the branch cannot
    suppress, or None when that is not decided."""
    levels = {}
    for b in result.get("branches", []):
        status = b["suppresses_hits"]["status"]
        if status == UNSAT:
            levels[b["branch"]] = NO_WITNESS
        elif status == SAT and b.get("witnessed_level") in RANK:
            levels[b["branch"]] = RANK[b["witnessed_level"]]
        else:
            levels[b["branch"]] = None
    return levels


EXPOSURE_LEVELS = ("FREE", "UNPRIV")
DEFAULT_RATE_BOUND = 0.3


def catalogue_exposure(rule, cfg, prof):
    """Catalogued (field, value) pairs a level's attacker can use to make an exclusion suppress a
    hit: for each low level and each catalogue value of a constrained field, is there a
    suppressed event at that level carrying exactly that value? UNKNOWN counts as exposed."""
    from .profiles import level_formula
    from .structure import exclusion_branches
    try:
        branches = exclusion_branches(rule)
        suppressed = And(shadow_formula(rule), Not(rule.formula))
    except (UnsupportedStructure, RecursionError):
        return None
    category = rule.logsource.get("category")
    det = rule.doc["detection"]
    used = {str(key).split("|")[0] for ident in exclusion_only_ids(rule)
            for m in (det[ident] if isinstance(det[ident], list) else [det[ident]]) if isinstance(m, dict) for key in m}
    out = {}
    for level in EXPOSURE_LEVELS:
        exposed = set()
        for field, values in _class_fields(prof, level):
            if field not in used:
                continue
            for value in values:
                pin = compile_value(field, [], value, f"{field} (catalogue)")
                for _, _, branch, _ in branches:
                    query = And(suppressed, branch)
                    scoped = And(query, level_formula(prof, level, query, category), pin)
                    if solve(scoped, analyses._budget(cfg)).status != UNSAT:
                        exposed.add((field, value))
                        break
        out[level] = exposed
    return out


def defensive_benefit(rule, candidate, base, cfg, profile_name, prof=None, exposure_before=None):
    after = analyses.exclusions(candidate, cfg, profile_name)
    before_levels, after_levels = _levels(base), _levels(after)
    name = lambda rank: None if rank is None else LEVELS[rank] if rank < NO_WITNESS else "NONE"
    branches, gain, regressed, undecided = {}, 0, False, False
    for label, rank in before_levels.items():
        new_rank = after_levels.get(label)
        branches[label] = {"before": name(rank), "after": name(new_rank)}
        if rank is None or new_rank is None:
            undecided = True
            continue
        gain += max(0, new_rank - rank)
        regressed |= new_rank < rank
    witnesses = [b.get("evasion_witness") for b in base.get("branches", []) if b.get("evasion_witness")]
    closed = sum(matcher.evaluate(candidate.doc, w, semantic_profile=analyses._profile(cfg)) is True
                 for w in witnesses)
    result = {"verdict_before": base.get("verdict"), "verdict_after": after.get("verdict"),
              "branch_levels": branches, "level_gain": gain, "regressed": regressed, "undecided": undecided,
              "original_witnesses": len(witnesses), "original_witnesses_now_detected": closed,
              "closes_catalogued_evasion": gain > 0 and not regressed and not undecided}
    exposure_after = catalogue_exposure(candidate, cfg, prof) if prof is not None and exposure_before else None
    if exposure_after is not None:
        result["catalogue_exposure"] = {level: {"before": len(exposure_before[level]), "after": len(exposure_after[level]),
                                                "removed": sorted(v for _, v in exposure_before[level] - exposure_after[level])[:50]}
                                        for level in EXPOSURE_LEVELS}
        grew = any(exposure_after[level] - exposure_before[level] for level in EXPOSURE_LEVELS)
        shrank = any(exposure_before[level] - exposure_after[level] for level in EXPOSURE_LEVELS)
        result["reduces_exposure"] = shrank and not grew
        result["regressed"] = regressed or grew
    else:
        result["reduces_exposure"] = False
    result["beneficial"] = (result["closes_catalogued_evasion"] or result["reduces_exposure"]) and not result["regressed"]
    return result


# --------------------------------------------------------------------------- review
def review(rule, events, cfg=None, profile=None, *, fractions=(0.5, 0.25, 0.25), time_field="UtcTime",
           max_alert_rate=None, max_values=analyses.MAX_EVIDENCE_VALUES):
    cfg = dict(cfg or {})
    semantic_profile = analyses._profile(cfg)
    out = {"rule": rule.title, "id": rule.rid, "path": rule.path, "semantic_profile": semantic_profile,
           "candidates": [], "policy": {"max_new_alert_rate_upper_95": max_alert_rate,
                                         "selection_split": "validation", "fractions": list(fractions)}}
    if not rule.ok:
        return dict(out, decision="ABSTAIN", reasons=[rule.error], error=rule.error)
    events = list(events or [])
    train, validation, test = split_events(events, fractions, time_field)
    out["splits"] = {"train": len(train), "validation": len(validation), "test": len(test), "time_field": time_field}
    base = analyses.exclusions(rule, cfg, profile)
    out["baseline"] = {"verdict": base.get("verdict"), "profile": base.get("profile"),
                       "witnessed_levels": {b["branch"]: b.get("witnessed_level") for b in base.get("branches", [])}}
    if base.get("verdict") in ("NO_EXCLUSIONS", "INERT_EXCLUSIONS"):
        return dict(out, decision="ABSTAIN", reasons=[f"nothing to repair: {base['verdict']}"])
    if base.get("verdict") == "UNDETERMINED":
        reason = base.get("error") or "; ".join(base.get("reasons", [])) or "baseline exclusion analysis undetermined"
        return dict(out, decision="ABSTAIN", reasons=[f"baseline UNDETERMINED: {reason}"], error="baseline undetermined")
    try:
        prof = profile_for(rule, cfg.get("profile") or profile) if semantic_profile == "scalar-v1" else None
    except ProfileError:
        prof = None

    built = []
    anchored = _anchor_candidate(rule)
    if anchored:
        built.append(("anchor", "anchor rooted contains/endswith exclusions", *anchored))
    try:
        doc, changes, _, _ = analyses.evidence_candidate(rule, train, cfg, max_values)
        if any("to" in item for change in changes for item in change["items"]):
            built.append(("evidence-exact", "narrow exclusions to values observed in training", doc, changes))
    except ValueError:
        pass
    exposure = catalogue_exposure(rule, cfg, prof) if prof is not None else None
    if exposure is not None:
        out["baseline"]["catalogue_exposure"] = {level: len(exposure[level]) for level in EXPOSURE_LEVELS}
    if prof is not None:
        try:
            carve = _carve_candidate(rule, base, prof, cfg)
            if carve:
                built.append(("carve-out", "remove catalogued abusable values from used exclusions", *carve))
            observed = _observed_catalogue_values(rule, train, prof, semantic_profile)
            if observed:
                partial = _carve_candidate(rule, base, prof, cfg, keep=observed)
                if partial:
                    built.append(("carve-out-unobserved",
                                  "remove catalogued abusable values except those seen in benign training suppressions",
                                  partial[0], partial[1] + [{"kept_benign_values": sorted(v for _, v in observed)}]))
                if anchored:
                    combined = _carve_candidate(rule, base, prof, cfg, base_doc=anchored[0])
                    if combined:
                        built.append(("anchor+carve-out", "anchoring plus catalogue carve-out",
                                      combined[0], anchored[1] + combined[1]))
        except (ValueError, UnsupportedStructure) as exc:
            out.setdefault("notes", []).append(f"carve-out unavailable: {exc}")

    for cid, description, doc, changes in built:
        candidate = compile_rule(doc, rule.path)
        row = {"id": cid, "description": description, "changes": changes,
               "training_values": sum(item.get("values", 0) for change in changes for item in change.get("items", []))}
        row["proofs"] = prove(rule, candidate, cfg)
        if row["proofs"].get("proven"):
            row["defensive_benefit"] = defensive_benefit(rule, candidate, base, cfg, profile, prof, exposure)
            row["benign"] = {name: benign_impact(rule.doc, candidate.doc, split, semantic_profile)
                             for name, split in (("train", train), ("validation", validation), ("held_out_test", test))}
        row["patch"] = "".join(unified_diff(dump_rule(rule.doc).splitlines(keepends=True),
                                            dump_rule(candidate.doc).splitlines(keepends=True),
                                            fromfile="original.yml", tofile=f"{cid}.yml"))
        row["document"] = candidate.doc
        out["candidates"].append(row)
    _decide(out, max_alert_rate)
    return out


def _exposure_after(c):
    exposure = c["defensive_benefit"].get("catalogue_exposure")
    return tuple(exposure[level]["after"] for level in EXPOSURE_LEVELS) if exposure else (math.inf, math.inf)


def _decide(out, max_alert_rate):
    """Recommend only within the alert budget measured on validation. The default budget is
    zero observed new alerts; --max-alert-rate instead bounds the one-sided 95% rate."""
    proven = [c for c in out["candidates"] if c["proofs"].get("proven")]
    beneficial = [c for c in proven if c["defensive_benefit"]["beneficial"]]
    for c in proven:
        c["frontier_point"] = {"exposure_after": list(_exposure_after(c)), "level_gain": c["defensive_benefit"]["level_gain"],
                               "validation_new_alerts": c["benign"]["validation"]["new_alerts"]}
    for c in proven:
        p = c["frontier_point"]
        c["pareto_optimal"] = c in beneficial and not any(
            tuple(q["frontier_point"]["exposure_after"]) <= tuple(p["exposure_after"])
            and q["frontier_point"]["validation_new_alerts"] <= p["validation_new_alerts"]
            and q["frontier_point"] != p for q in beneficial)
    reasons = []
    if not out["candidates"]:
        reasons.append("no repair candidate could be built")
    elif not proven:
        reasons.append("no candidate passed preservation, confinement and effect proofs")
    elif not beneficial:
        reasons.append("no proven candidate reduces catalogued exposure or closes a catalogued evasion; "
                       "added alerts would buy no demonstrated benefit")
    if reasons:
        out.update(decision="ABSTAIN", reasons=reasons, recommended=None)
        return

    def within_budget(c):
        v = c["benign"]["validation"]
        if v["originally_suppressed"] == 0:
            return False
        if max_alert_rate is None:
            # Zero observed alerts, and enough evidence that the one-sided 95% bound on the rate
            # is at most DEFAULT_RATE_BOUND (nine or more validation suppressions).
            return v["new_alerts"] == 0 and v["new_alert_rate_upper_95"] <= DEFAULT_RATE_BOUND
        return v["new_alert_rate_upper_95"] <= max_alert_rate

    affordable = [c for c in beneficial if within_budget(c)]
    # Ties prefer fewer values copied from training telemetry: they are what fails to
    # generalize to unseen benign variants.
    rank = lambda c: (_exposure_after(c), -c["defensive_benefit"]["level_gain"],
                      c["benign"]["validation"]["new_alerts"], c["training_values"], len(c["patch"]))
    out["frontier"] = [c["id"] for c in beneficial if c["pareto_optimal"]]
    if affordable:
        best = min(affordable, key=rank)
        out.update(decision="RECOMMEND", recommended=best["id"],
                   reasons=["within the validation alert budget; analyst approval is required before deployment"])
        return
    best = min(beneficial, key=lambda c: (c["benign"]["validation"]["new_alerts"], _exposure_after(c)))
    v = best["benign"]["validation"]
    if not any(c["benign"]["validation"]["originally_suppressed"] for c in beneficial):
        reason = "validation telemetry contains no suppressed benign events; alert impact is unmeasured"
    elif v["new_alerts"] == 0 and max_alert_rate is None:
        reason = (f"no validation alerts, but {v['originally_suppressed']} validation suppressions bound the alert "
                  f"rate only below {v['new_alert_rate_upper_95']:.2f}; more benign evidence is needed")
    else:
        reason = "beneficial candidates exceed the validation alert budget; choose from the frontier"
    out.update(decision="ANALYST_REVIEW", recommended=None, suggested=best["id"], reasons=[reason])
