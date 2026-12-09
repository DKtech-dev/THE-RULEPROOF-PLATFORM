"""RuleProof analyses. Every answer is PROVEN (UNSAT), WITNESSED (SAT + witness replayed
through the independent matcher) or UNDETERMINED (with the reason)."""
from __future__ import annotations
import copy
from time import monotonic

from .logic import And, Not, atoms
from .solver import solve, Budget, Result, SAT, UNSAT, UNKNOWN
from .structure import shadow_formula, exclusion_branches, exclusion_only_ids, UnsupportedStructure
from .profiles import LEVELS, has_bounds, level_formula, matches_level, profile_for, ProfileError
from . import matcher
from .sigma import compile_rule, dump_rule, escape_sigma_string
from .semantics import SCALAR, INDEXED_VALUES, require_profile
from difflib import unified_diff


def _profile(cfg):
    return require_profile((cfg or {}).get("semantic_profile", SCALAR))


def _budget(cfg):
    cfg = cfg or {}
    return Budget(cfg.get("max_nodes", 200_000), cfg.get("max_product_states", 50_000),
                  deadline=cfg.get("deadline"), semantic_profile=_profile(cfg))


def _confirm(doc, w, expect_full, expect_shadow=None, *, semantic_profile=SCALAR):
    """Replay a witness through the independent matcher. True/False/None."""
    if w is None:
        return None
    full = matcher.evaluate(doc, w, semantic_profile=semantic_profile)
    if full is None:
        return None
    ok = full == expect_full
    if expect_shadow is not None:
        sh = matcher.evaluate(doc, w, shadow=True, semantic_profile=semantic_profile)
        if sh is None:
            return None
        ok = ok and sh == expect_shadow
    return ok


def _validated(result, confirm, cfg=None, docs=()):
    deadline = (cfg or {}).get("deadline")
    if deadline is not None and monotonic() >= deadline:
        return Result(UNKNOWN, reasons=["timeout"], nodes=result.nodes)
    if result.status != SAT:
        return result
    verdict = confirm(result.witness) if result.witness is not None else None
    if deadline is not None and monotonic() >= deadline:
        return Result(UNKNOWN, reasons=["timeout during witness replay"], nodes=result.nodes)
    if verdict is True:
        return result
    if verdict is False:
        reason = "witness replay rejected the candidate"
    else:
        # Name the construct the independent matcher refused, when the rule itself is the cause.
        why = next((r for r in (matcher.refusal(d, semantic_profile=_profile(cfg)) for d in docs if d is not None) if r), None)
        reason = "witness replay was undecided" + (f": {why}" if why else "")
    return Result(UNKNOWN, reasons=[reason], nodes=result.nodes)


def _res(r):
    d = {"status": r.status}
    if r.witness is not None:
        d["witness"] = r.witness
        d["witness_confirmed"] = True
    if r.reasons:
        d["reasons"] = r.reasons
    return d


# ---------------------------------------------------------------------------
def check(rule, cfg=None):
    """Satisfiability lints: dead rule, dead identifiers."""
    semantic_profile = _profile(cfg)
    out = {"rule": rule.title, "id": rule.rid, "path": rule.path, "semantic_profile": semantic_profile}
    if not rule.ok:
        out["error"] = rule.error
        out["rule_satisfiable"] = _res(Result(UNKNOWN, reasons=[rule.error]))
        return out
    r = _validated(solve(rule.formula, _budget(cfg)), lambda w: _confirm(rule.doc, w, True, semantic_profile=semantic_profile), cfg,
                   (rule.doc,))
    out["rule_satisfiable"] = _res(r)
    dead, undecided = [], {}
    for name, f in rule.ids.items():
        rr = _validated(solve(f, _budget(cfg)), lambda w: matcher.evaluate_search(rule.doc, name, w, semantic_profile=semantic_profile), cfg,
                        (rule.doc,))
        if rr.status == UNSAT:
            dead.append(name)
        elif rr.status == UNKNOWN:
            undecided[name] = rr.reasons
    out["unsatisfiable_identifiers"] = dead          # proven: can never match any event
    out["undetermined_identifiers"] = undecided      # with reasons
    if r.status == SAT:
        found, complete = redundant_identifiers(rule, cfg, skip=set(dead), share=0.5)
        out["redundant_identifiers"] = found
        if not complete:
            out["redundancy_incomplete"] = True
    return out


REDUNDANCY = {"both": "never affects whether the rule matches",
              "true": "is implied by the rest of the condition: replacing it with true changes nothing",
              "false": "is covered by the rest of the condition: replacing it with false changes nothing"}


def _equivalent(f, g, cfg):
    first = solve(And(f, Not(g)), _budget(cfg))
    if first.status != UNSAT:
        return first.status
    return solve(And(g, Not(f)), _budget(cfg)).status


REDUNDANCY_DEFAULT_SECONDS = 1.0


def redundant_identifiers(rule, cfg=None, skip=(), share=None):
    """Search identifiers whose value is irrelevant to the rule. X is redundant when the rule is
    equivalent to the rule with X replaced by true, or by false (both proven by refutation).
    Undecided comparisons are not reported. Dead identifiers are reported separately.

    With `share`, the analysis uses at most that fraction of the time left before the caller's
    deadline, so a slow redundancy query cannot turn the rule's own verdict into a timeout.
    Returns (findings, complete)."""
    from .sigma import cond_to_formula
    from .logic import TRUE, FALSE
    cfg = dict(cfg or {})
    deadline = cfg.get("deadline")
    if share is not None and deadline is not None:
        cfg["deadline"] = monotonic() + max(0.0, deadline - monotonic()) * share
    elif share is not None:
        # Without a caller deadline (library use), the analysis still must not hold up the
        # rule's own verdicts: it gets a fixed time cap and reports itself incomplete.
        cfg["deadline"] = monotonic() + REDUNDANCY_DEFAULT_SECONDS
    found, complete = {}, True
    referenced = _referenced(rule.cond_ast)
    for name in rule.ids:
        if name in skip or name not in referenced:
            continue
        if cfg.get("deadline") is not None and monotonic() >= cfg["deadline"]:
            return found, False
        verdicts = {}
        for label, constant in (("true", TRUE), ("false", FALSE)):
            variant = cond_to_formula(rule.cond_ast, dict(rule.ids, **{name: constant}))
            verdicts[label] = _equivalent(rule.formula, variant, cfg)
        if UNKNOWN in verdicts.values():
            complete = False
        if verdicts["true"] == UNSAT and verdicts["false"] == UNSAT:
            found[name] = "both"
        elif verdicts["true"] == UNSAT:
            found[name] = "true"
        elif verdicts["false"] == UNSAT:
            found[name] = "false"
    return found, complete


def _referenced(ast):
    if ast is None:
        return set()
    if ast[0] == "id":
        return {ast[1]}
    if ast[0] == "not":
        return _referenced(ast[1])
    if ast[0] in ("and", "or"):
        return set().union(*(_referenced(child) for child in ast[1]))
    return set()


# ---------------------------------------------------------------------------
def exclusions(rule, cfg=None, profile=None):
    """ARC v2: per exclusion branch, can it suppress an event the rule would otherwise flag,
    and what is the minimum attacker level (relative to the threat profile) that can do so."""
    semantic_profile = _profile(cfg)
    out = {"rule": rule.title, "id": rule.rid, "path": rule.path, "semantic_profile": semantic_profile}
    if not rule.ok:
        out["error"] = rule.error
        out["verdict"] = "UNDETERMINED"
        return out
    try:
        branches = exclusion_branches(rule)
        shadow = shadow_formula(rule)
    except (UnsupportedStructure, RecursionError) as exc:
        out.update(verdict="UNDETERMINED", error=str(exc), any_suppression=UNKNOWN, branches=[])
        return out
    if not branches:
        out["verdict"] = "NO_EXCLUSIONS"
        out["branches"] = []
        return out
    try:
        if semantic_profile != SCALAR:
            raise ProfileError("capability bounds are defined only for scalar-v1")
        prof = profile_for(rule, (cfg or {}).get("profile") or profile)
    except ProfileError as exc:
        prof = None
        out["profile_error"] = str(exc)
    out["profile"] = prof["name"] if prof else None
    if prof is not None:
        out["profile_provenance"] = {"sha256": prof["_sha256"],
                                     "assumptions": prof.get("assumptions", []),
                                     "has_bound": has_bounds(prof)}
    suppressed = And(shadow, Not(rule.formula))
    any_effect = _validated(solve(suppressed, _budget(cfg)),
                            lambda w: _confirm(rule.doc, w, False, True, semantic_profile=semantic_profile), cfg, (rule.doc,))
    out["any_suppression"] = any_effect.status
    out["suppression_result"] = _res(any_effect)
    results = []
    category = rule.logsource.get("category")
    for label, guard, branch, ids in branches:
        row = {"branch": label, "identifiers": ids}
        query = And(suppressed, branch)

        def confirm_branch(w):
            verdict = _confirm(rule.doc, w, False, True, semantic_profile=semantic_profile)
            return matcher.evaluate_guard(rule.doc, guard, w, semantic_profile=semantic_profile) if verdict is True else verdict

        result = _validated(solve(query, _budget(cfg)), confirm_branch, cfg, (rule.doc,))
        row["suppresses_hits"] = _res(result)
        if result.status == SAT and prof is not None:
            _capability(row, prof, query, category, confirm_branch, cfg)
        results.append(row)
    out["branches"] = results
    out["verdict"] = _rule_verdict(results, any_effect.status)
    out["lowest_unrefuted_level"] = _lowest_unrefuted(results, any_effect.status) if prof else None
    return out


POSSIBLE = "POSSIBLE"


def _capability(row, prof, query, category, confirm_branch, cfg):
    """Per level: SAT is a replayed catalogue witness, UNSAT a refutation under the capability
    bound, POSSIBLE a replayed bound witness without a catalogue witness, UNKNOWN otherwise."""
    bounded = has_bounds(prof)
    row["capability"] = None
    row["level_statuses"] = {}
    for level in LEVELS:
        def confirm(w, kind):
            verdict = confirm_branch(w)
            if verdict is not True:
                return verdict
            verdict = matches_level(prof, level, query, w, category, kind)
            if verdict is True and kind == "catalogue" and bounded:
                # A catalogue witness outside the bound means the profile contradicts itself.
                verdict = matches_level(prof, level, query, w, category, "bound")
            return verdict

        def at(kind):
            scoped = And(query, level_formula(prof, level, query, category, kind))
            return _validated(solve(scoped, _budget(cfg)), lambda w: confirm(w, kind), cfg)

        witnessed = at("catalogue")
        if witnessed.status == SAT:
            row["level_statuses"][level] = SAT
            row["witnessed_level"] = level
            if not row.get("level_reasons") and "possible_level" not in row:
                row["capability"] = level
            row["evasion_witness"] = witnessed.witness
            row["evasion_witness_confirmed"] = True
            break
        reasons = list(witnessed.reasons)
        if not bounded:
            row["level_statuses"][level] = UNKNOWN
            row.setdefault("level_reasons", {})[level] = reasons + [
                "profile defines no capability bound, so no level can be refuted"]
            continue
        bound = at("bound")
        if bound.status == UNSAT:
            row["level_statuses"][level] = UNSAT
        elif bound.status == SAT:
            row["level_statuses"][level] = POSSIBLE
            if "possible_level" not in row:
                row["possible_level"] = level
                row["possible_witness"] = bound.witness
                row["possible_witness_confirmed"] = True
        else:
            row["level_statuses"][level] = UNKNOWN
            row.setdefault("level_reasons", {})[level] = reasons + list(bound.reasons)
    row["lower_levels_undecided"] = any(
        status != UNSAT for level, status in row["level_statuses"].items() if level != row.get("witnessed_level"))


def _lowest_unrefuted(branches, any_suppression):
    if any_suppression == UNSAT:
        return None
    for level in LEVELS:
        statuses = [UNSAT if b["suppresses_hits"]["status"] == UNSAT
                    else b.get("level_statuses", {}).get(level, UNKNOWN) for b in branches]
        if any(status != UNSAT for status in statuses):
            return level
    return None


def _rule_verdict(branches, any_suppression):
    if any_suppression == UNSAT:
        return "INERT_EXCLUSIONS" if all(b["suppresses_hits"]["status"] == UNSAT for b in branches) else "UNDETERMINED"
    names = ("EVADABLE_FREE", "EVADABLE_UNPRIV", "RESISTS_UNPRIV", "RESISTS_PRIV")
    for level, verdict in zip(LEVELS, names):
        statuses = [UNSAT if b["suppresses_hits"]["status"] == UNSAT
                    else b.get("level_statuses", {}).get(level, UNKNOWN) for b in branches]
        if SAT in statuses:
            return verdict
        if POSSIBLE in statuses and all(status in (UNSAT, POSSIBLE) for status in statuses):
            # Complete: lower levels are refuted, and a replayed event within this level's
            # capability bound is suppressed, but no catalogued event is.
            return f"POSSIBLY_EVADABLE_{level}"
        if any(status != UNSAT for status in statuses):
            break                     # this level is neither witnessed nor refuted for every branch
    return "UNDETERMINED"


# ---------------------------------------------------------------------------
def diff(rule_a, rule_b, cfg=None):
    """Semantic change impact between two versions of a rule."""
    out = {"a": rule_a.path, "b": rule_b.path, "title": rule_b.title or rule_a.title,
           "semantic_profile": _profile(cfg)}
    lost = subsumes(rule_a, rule_b, cfg)
    gained = subsumes(rule_b, rule_a, cfg)
    out["lost_detections"] = _res(lost)
    out["new_matches"] = _res(gained)
    out["logsource_changed"] = rule_a.scope != rule_b.scope
    if out["logsource_changed"] and rule_a.ok and rule_b.ok:
        # The overall verdict stays undetermined: comparing scopes needs field mapping. The logic
        # comparison tells a reviewer whether anything besides the declared scope changed.
        logic = (subsumes(rule_a, rule_b, cfg, ignore_scope=True).status,
                 subsumes(rule_b, rule_a, cfg, ignore_scope=True).status)
        out["logsource_change"] = {"before": rule_a.logsource, "after": rule_b.logsource,
                                   "detection_logic": _VERDICTS.get(logic, "UNDETERMINED")}
    st = (lost.status, gained.status)
    if st == (UNSAT, UNSAT):
        v = "EQUIVALENT"
    elif st == (UNSAT, SAT):
        v = "BROADENED"            # strictly more events match; nothing lost
    elif st == (SAT, UNSAT):
        v = "NARROWED"             # some detections lost; nothing gained
    elif st == (SAT, SAT):
        v = "CHANGED"
    else:
        v = "UNDETERMINED"
    out["verdict"] = v
    return out


def _pair(da, db, w, ea, eb, semantic_profile):
    if w is None:
        return None
    a = matcher.evaluate(da, w, semantic_profile=semantic_profile)
    b = matcher.evaluate(db, w, semantic_profile=semantic_profile)
    if a is None or b is None:
        return None
    return a == ea and b == eb


# ---------------------------------------------------------------------------
def _rooted(v):
    s = str(v)
    return s.startswith("/") or s.startswith("\\\\") or (len(s) > 2 and s[1] == ":" and s[2] == "\\")


def _anchor_key(key, values):
    """Mechanical anchoring rewrite of one map key, preserving every other modifier in order.
    endswith(rooted) -> drop endswith (exact);  contains(rooted) -> startswith."""
    fieldname, *mods = key.split("|")
    lm = [m.lower() for m in mods]
    vals = values if isinstance(values, list) else [values]
    if not vals or not all(isinstance(v, str) and _rooted(v) for v in vals):
        return None
    if "endswith" in lm:
        i = lm.index("endswith")
        new = mods[:i] + mods[i + 1:]
    elif "contains" in lm:
        i = lm.index("contains")
        new = mods[:i] + ["startswith"] + mods[i + 1:]
    else:
        return None
    return "|".join([fieldname] + new)


def harden(rule, cfg=None, benign_events=None, profile=None):
    """Propose anchoring repairs for exclusion-only identifiers; ACCEPT a repair only if the
    solver proves it loses no detection (Rule_orig ∧ ¬Rule_new is UNSAT). Optionally replay a
    benign event corpus to measure preserved suppressions."""
    semantic_profile = _profile(cfg)
    out = {"rule": rule.title, "id": rule.rid, "path": rule.path, "proposals": [], "semantic_profile": semantic_profile}
    if not rule.ok:
        out["error"] = rule.error
        out["accepted"] = False
        out["no_lost_detections"] = UNKNOWN
        return out
    targets = exclusion_only_ids(rule)
    det = rule.doc["detection"]
    if benign_events is not None:
        benign_events = list(benign_events)
    for ident in sorted(targets):
        maps = det[ident] if isinstance(det[ident], list) else [det[ident]]
        for mi, m in enumerate(maps):
            if not isinstance(m, dict):
                continue
            for key, val in m.items():
                if key is None:
                    continue
                nk = _anchor_key(str(key), val)
                if nk is None or nk in m:
                    continue
                newdoc = copy.deepcopy(rule.doc)
                tgt = newdoc["detection"][ident]
                tgt = tgt[mi] if isinstance(tgt, list) else tgt
                items = list(tgt.items())
                tgt.clear()
                for k, v in items:
                    tgt[nk if k == key else k] = v
                out["proposals"].append(_verify_repair(rule, newdoc, ident, key, nk, cfg, benign_events, profile))
    return out


def _verify_repair(rule, newdoc, ident, key, nk, cfg, benign, profile):
    semantic_profile = _profile(cfg)
    proposal = {"identifier": ident, "from": key, "to": nk}
    new = _repair_gate(proposal, rule, newdoc, cfg, profile)
    if benign is not None:
        kept = new_alerts = undecided = 0
        for event in benign:
            old = matcher.evaluate(rule.doc, event, semantic_profile=semantic_profile)
            edited = matcher.evaluate(new.doc, event, semantic_profile=semantic_profile)
            if old is None or edited is None:
                undecided += 1
            elif old is False and edited is True:
                new_alerts += 1
            elif old is False and edited is False:
                kept += 1
        proposal["benign_replay"] = {"events": len(benign), "still_suppressed_or_quiet": kept,
                                     "new_alerts": new_alerts, "undecided": undecided}
        if "false_positive_impact" in proposal:
            proposal["false_positive_impact"].update(measured=True, benign_new_alerts=new_alerts,
                                                     benign_undecided=undecided, benign_events=len(benign))
    return proposal


_VERDICTS = {(UNSAT, UNSAT): "EQUIVALENT", (UNSAT, SAT): "BROADENED", (SAT, UNSAT): "NARROWED",
             (SAT, SAT): "CHANGED"}


def subsumes(rule_a, rule_b, cfg=None, *, ignore_scope=False):
    """Decide whether A has a witnessed match outside B in the same logsource scope."""
    if not (rule_a.ok and rule_b.ok):
        return Result(UNKNOWN, reasons=[rule_a.error or rule_b.error])
    if rule_a.scope != rule_b.scope and not ignore_scope:
        return Result(UNKNOWN, reasons=["rules have different logsource scopes"])
    result = solve(And(rule_a.formula, Not(rule_b.formula)), _budget(cfg))
    return _validated(result, lambda w: _pair(rule_a.doc, rule_b.doc, w, True, False, _profile(cfg)), cfg,
                      (rule_a.doc, rule_b.doc))


def _repair_gate(out, rule, newdoc, cfg, profile):
    semantic_profile = _profile(cfg)
    new = compile_rule(newdoc, rule.path)
    out["accepted"] = False
    if not new.ok:
        out.update(why=new.error, no_lost_detections=UNKNOWN)
        return new
    if rule.ids.keys() != new.ids.keys() or rule.cond_ast != new.cond_ast:
        out.update(why="repair changed the search identifiers or condition", no_lost_detections=UNKNOWN)
        return new
    if any(a.kind == "unsup" for a in (*atoms(rule.formula), *atoms(new.formula))):
        out.update(why="repair contains unsupported predicates", no_lost_detections=UNKNOWN)
        return new
    out["exclusion_widening"] = {}
    for name in rule.ids:
        if rule.ids[name] == new.ids[name]:
            continue
        query = And(new.ids[name], Not(rule.ids[name]))

        def confirm(event):
            before = matcher.evaluate_search(rule.doc, name, event, semantic_profile=semantic_profile)
            after = matcher.evaluate_search(new.doc, name, event, semantic_profile=semantic_profile)
            return None if before is None or after is None else before is False and after is True

        result = _validated(solve(query, _budget(cfg)), confirm, cfg)
        out["exclusion_widening"][name] = _res(result)
        if result.status != UNSAT:
            out.update(why="could not prove that the edited exclusion stays within its original matches",
                       no_lost_detections=UNKNOWN)
            return new
    lost = subsumes(rule, new, cfg)
    gained = subsumes(new, rule, cfg)
    out["no_lost_detections"] = lost.status
    out["lost_detections"] = _res(lost)
    out["newly_detected"] = _res(gained)
    if lost.status != UNSAT:
        out["why"] = "could not prove the rewrite loses no detection"
    elif gained.status == UNKNOWN:
        out["why"] = "could not validate a newly detected event"
    elif gained.status == UNSAT:
        out["why"] = "rewrite has no effect"
    else:
        out["accepted"] = True
        before, after = exclusions(rule, cfg, profile), exclusions(new, cfg, profile)
        out["exclusion_verdict_before"] = before["verdict"]
        out["exclusion_verdict_after"] = after["verdict"]
        out["exclusion_before"] = _exclusion_summary(before)
        out["exclusion_after"] = _exclusion_summary(after)
        # Detection preservation is proven. The rewrite also alerts on events the original
        # excluded (newly_detected is a replayed example), so it can add false positives.
        out["false_positive_impact"] = {
            "adds_alerts_on_previously_excluded_events": True,
            "example": gained.witness,
            "measured": False,
            "note": "benign impact is measured only on supplied benign events"}
        out["hardened_rule"] = new.doc
        out["patch"] = "".join(unified_diff(dump_rule(rule.doc).splitlines(keepends=True),
                                            dump_rule(new.doc).splitlines(keepends=True),
                                            fromfile="original.yml", tofile="proposed.yml"))
    return new


def _exclusion_summary(result):
    return {"verdict": result.get("verdict"),
            "lowest_unrefuted_level": result.get("lowest_unrefuted_level"),
            "witnessed_levels": {b["branch"]: b.get("witnessed_level") for b in result.get("branches", [])},
            "possible_levels": {b["branch"]: b.get("possible_level") for b in result.get("branches", [])
                                if b.get("possible_level")}}


# ---------------------------------------------------------------------------
# Evidence-guided hardening (issue C): narrow an exclusion to the exact values it was
# observed suppressing in benign telemetry, then PROVE the rewrite loses no detection.
_EVIDENCE_OK_MODS = {"endswith", "contains", "startswith", "all"}
MAX_EVIDENCE_VALUES = 50


def _evidence_item_ok(key, val):
    fname, *mods = str(key).split("|")
    lm = [m.lower() for m in mods]
    if not fname or any(m not in _EVIDENCE_OK_MODS for m in lm):
        return None
    vals = val if isinstance(val, list) else [val]
    if not vals or any(not isinstance(v, str) for v in vals):
        return None
    return fname


def evidence_candidate(rule, events, cfg=None, max_values=MAX_EVIDENCE_VALUES):
    """Build the exact-value narrowing of every exclusion-only item from observed suppressions.

    Returns (document, changes, evidence, observations). Under indexed semantics only the
    elements that the original item matched are kept, so the narrowing stays inside it."""
    semantic_profile = _profile(cfg)
    det = rule.doc["detection"]
    try:
        branches = exclusion_branches(rule)
    except (UnsupportedStructure, RecursionError) as exc:
        raise ValueError(str(exc)) from exc
    guards = {}
    for _, guard, _, names in branches:
        for name in names:
            guards.setdefault(name, []).append(guard)
    observations = [(ev, matcher.evaluate(rule.doc, ev, semantic_profile=semantic_profile)) for ev in events]
    evidence = [ev for ev, matched in observations if matched is False
                and matcher.evaluate(rule.doc, ev, shadow=True, semantic_profile=semantic_profile) is True]
    newdoc = copy.deepcopy(rule.doc)
    changes = []
    for ident in sorted(exclusion_only_ids(rule)):
        supporting_events = [ev for ev in evidence if any(matcher.evaluate_guard(rule.doc, guard, ev, semantic_profile=semantic_profile) is True
                                                         for guard in guards.get(ident, ()))]
        maps = det[ident] if isinstance(det[ident], list) else [det[ident]]
        for mi, m in enumerate(maps):
            if not isinstance(m, dict):
                continue
            hits = [ev for ev in supporting_events if matcher._safe_search(ev, m, semantic_profile=semantic_profile)]
            if not hits:
                continue
            tgt = newdoc["detection"][ident]
            tgt = tgt[mi] if isinstance(tgt, list) else tgt
            items = list(tgt.items())
            new_items, changed = [], []
            for k, v in items:
                fname = _evidence_item_ok(k, v) if k is not None else None
                if fname is not None and (fname in tgt and fname != k or
                                          any(nk == fname for nk, _ in new_items)):
                    fname = None          # would collide with another key on the same field
                if fname is None:
                    new_items.append((k, v))
                    continue
                seen = set()
                for event in hits:
                    value = event.get(fname)
                    if semantic_profile == INDEXED_VALUES and isinstance(value, list):
                        values = [item for item in value if isinstance(item, str)
                                  and matcher._safe_search({fname: item}, {k: v}) is True]
                    else:
                        values = [value]
                    seen.update(item for item in values if isinstance(item, str))
                if not seen or len(seen) > max_values:
                    new_items.append((k, v))
                    if len(seen) > max_values:
                        changed.append({"item": k, "skipped": f"{len(seen)} distinct values > {max_values}"})
                    continue
                exact = sorted(escape_sigma_string(x) for x in seen)
                new_items.append((fname, exact if len(exact) > 1 else exact[0]))
                changed.append({"item": k, "to": fname, "values": len(exact), "matched_events": len(hits)})
            if any("to" in c for c in changed):
                tgt.clear()
                for k, v in new_items:
                    tgt[k] = v
            if changed:
                changes.append({"identifier": ident, "map": mi, "items": changed})
    return newdoc, changes, evidence, observations


def harden_from_evidence(rule, events, cfg=None, profile=None, max_values=MAX_EVIDENCE_VALUES):
    """For every exclusion-only identifier, replace each wildcard/endswith/contains item by the
    exact values that field took in `events` where that map matched. Accept the rewrite only
    with a proof that Rule_orig ∧ ¬Rule_new is UNSAT (no detection lost, for ALL events).
    Values are matched case-insensitively, as Sigma does by default."""
    semantic_profile = _profile(cfg)
    out = {"rule": rule.title, "id": rule.rid, "path": rule.path, "proposals": [], "semantic_profile": semantic_profile}
    if not rule.ok:
        out["error"] = rule.error
        out["accepted"] = False
        out["no_lost_detections"] = UNKNOWN
        return out
    try:
        newdoc, changes, evidence, observations = evidence_candidate(rule, events, cfg, max_values)
    except ValueError as exc:
        out.update(accepted=False, why=str(exc), no_lost_detections=UNKNOWN)
        return out
    out["changes"] = changes
    if not any("to" in it for c in changes for it in c["items"]):
        out["accepted"] = False
        out["why"] = "no exclusion item matched the evidence"
        return out
    new = _repair_gate(out, rule, newdoc, cfg, profile)
    if out["accepted"]:
        counts = [matcher.evaluate(new.doc, event, semantic_profile=semantic_profile) for event in evidence]
        out["benign_replay"] = {"suppressed_evidence": len(evidence), "still_suppressed": counts.count(False),
                                "new_alerts": counts.count(True), "undecided": counts.count(None)}
        pairs = [(old, matcher.evaluate(new.doc, event, semantic_profile=semantic_profile))
                 for event, old in observations]
        out["false_positive_impact"].update(
            measured=True, benign_events=len(pairs),
            benign_new_alerts=sum(old is False and new is True for old, new in pairs),
            benign_undecided=sum(old is None or new is None for old, new in pairs),
            note="impact measured on supplied events only")
        if any(value is not False for value in counts):
            out["accepted"] = False
            out["why"] = "rewrite did not preserve every confirmed benign suppression in the supplied evidence"
            del out["hardened_rule"]
    return out
