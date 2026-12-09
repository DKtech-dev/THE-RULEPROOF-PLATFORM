"""Edits of aggregation rules (`selection | count(F) by G > N` with `timeframe`).

Stream model. An input is a finite sequence of events with timestamps. A rule with base
condition S and aggregation (count, F, G, op, N, T) alerts for a window W of length T and a
group value g when agg({e in W : S(e), G(e) = g}) op N, where count() counts events and
count(F) counts distinct non-null values of F.

Lifting theorem (docs/concepts/theorems.md, T-AGG). Let two rules share (count, F, G, op, N, T)
with op in {>, >=}, and let S1, S2 be their base event sets.
  (1) If S1 = S2, the rules raise identical alerts on every stream (any op).
  (2) If S1 is a subset of S2, every alert of rule 1 is an alert of rule 2 (the aggregate is
      monotone in the selected multiset and the comparison is upward closed).
  (3) Strictness needs a stream: rule 2 alerts and rule 1 does not when the window holds
      k events of S2 minus S1 with equal group values, where k = N + 1 for `>` and N for `>=`
      (N >= 1), and for count(F) those events carry k distinct non-null values of F.
Condition (3) is sufficient, not necessary: with count(F), a stream can also mix events of
S1 and S2 minus S1; such cases stay undetermined. The search for such a stream is constructive: k witness events are found by the solver, each
replayed by the independent matcher, and the whole stream is replayed by `stream_alerts`.
Anything else (different aggregations, `<`, `near`, correlation documents) stays undetermined.
"""
from __future__ import annotations

import copy
import re

from . import matcher
from .logic import And, Not
from .sigma import Atom, compile_rule
from .solver import SAT, UNSAT, UNKNOWN, solve

MAX_STREAM_EVENTS = 64
_AGG = re.compile(
    r"^(?P<base>.+?)\s*\|\s*count\(\s*(?P<field>[\w.-]*)\s*\)\s*"
    r"(?:by\s+(?P<by>[\w.-]+(?:\s*,\s*[\w.-]+)*)\s*)?"
    r"(?P<op>>=|>)\s*(?P<n>\d+)\s*"
    r"(?:by\s+(?P<by2>[\w.-]+(?:\s*,\s*[\w.-]+)*)\s*)?$")


class AggregationUnsupported(ValueError):
    pass


def parse(doc):
    """(base document, spec) for a single-condition count aggregation; raises otherwise."""
    if not isinstance(doc, dict) or not isinstance(doc.get("detection"), dict):
        raise AggregationUnsupported("no detection section")
    det = doc["detection"]
    cond = det.get("condition")
    if isinstance(cond, list):
        if len(cond) != 1:
            raise AggregationUnsupported("several aggregation conditions")
        cond = cond[0]
    if not isinstance(cond, str):
        raise AggregationUnsupported("non-string condition")
    m = _AGG.match(cond.strip())
    if not m or (m["by"] and m["by2"]) or "|" in m["base"]:
        raise AggregationUnsupported(f"aggregation outside the supported fragment: {cond!r}")
    by = tuple(sorted(x.strip() for x in (m["by"] or m["by2"] or "").split(",") if x.strip()))
    field = m["field"] or None
    if field is not None and field in by:
        raise AggregationUnsupported("counted field is also a group field")
    spec = {"field": field, "by": by, "op": m["op"], "n": int(m["n"]), "timeframe": det.get("timeframe")}
    base = copy.deepcopy(doc)
    base["detection"]["condition"] = m["base"].strip()
    base["detection"].pop("timeframe", None)
    return base, spec


def stream_alerts(base_doc, spec, events, *, semantic_profile="scalar-v1"):
    """Groups that alert when all `events` fall into one window; None if undecided."""
    groups = {}
    for e in events:
        hit = matcher.evaluate(base_doc, e, semantic_profile=semantic_profile)
        if hit is None:
            return None
        if not hit:
            continue
        if any(e.get(g) is None for g in spec["by"]):
            return None              # backends disagree on events without a group value
        key = tuple(str(e[g]) for g in spec["by"])
        bucket = groups.setdefault(key, [0, set()])
        bucket[0] += 1
        if spec["field"] is not None and e.get(spec["field"]) is not None:
            bucket[1].add(str(e[spec["field"]]))
    out = set()
    for key, (count, distinct) in groups.items():
        value = count if spec["field"] is None else len(distinct)
        if (value > spec["n"]) if spec["op"] == ">" else (value >= spec["n"]):
            out.add(key)
    return out


def _exact(field, value):
    parts = tuple(("c", ch) for ch in value)
    return ("atom", Atom(field, "str", (parts, True), f"{field}|cased: {value!r}"))


def _stream_witness(gain, lose, spec, cfg):
    """A stream on which `gain` alerts and `lose` does not, or a status explaining why not."""
    from .analyses import _budget
    k = spec["n"] + 1 if spec["op"] == ">" else spec["n"]
    if k < 1:
        return UNKNOWN, None, "threshold admits an empty window"
    if k > MAX_STREAM_EVENTS:
        return UNKNOWN, None, f"threshold needs more than {MAX_STREAM_EVENTS} witness events"
    base = And(gain.formula, Not(lose.formula),
               *[("atom", Atom(g, "exists", True, f"{g}|exists: true")) for g in spec["by"]],
               *[Not(("atom", Atom(g, "null", None, f"{g}: null"))) for g in spec["by"]])
    events, seen = [], []
    for _ in range(k if spec["field"] is not None else 1):
        extra = [Not(_exact(spec["field"], v)) for v in seen]
        if spec["field"] is not None:
            extra.append(Not(("atom", Atom(spec["field"], "null", None, f"{spec['field']}: null"))))
        result = solve(And(base, *extra), _budget(cfg))
        if result.status != SAT:
            if result.status == UNSAT and not events:
                return UNSAT, None, None
            return UNKNOWN, None, "could not find enough distinct witness events"
        w = dict(result.witness)
        if spec["field"] is not None:
            seen.append(str(w.get(spec["field"])))
        if events and any(str(events[0].get(g)) != str(w.get(g)) for g in spec["by"]):
            # Pin the group to the first witness's values and solve again.
            pin = [_exact(g, str(events[0][g])) for g in spec["by"]]
            result = solve(And(base, *extra, *pin), _budget(cfg))
            if result.status != SAT:
                return UNKNOWN, None, "could not find witnesses sharing one group"
            w = dict(result.witness)
            if spec["field"] is not None:
                seen[-1] = str(w.get(spec["field"]))
        events.append(w)
    if spec["field"] is None:
        events = [dict(events[0]) for _ in range(k)]
    return SAT, events, None


def diff(doc_a, doc_b, cfg=None):
    """Stream-level verdict for two versions of an aggregation rule."""
    from . import analyses
    out = {"verdict": "UNDETERMINED", "model": "aggregation-stream-v1"}
    try:
        base_a, spec_a = parse(doc_a)
        base_b, spec_b = parse(doc_b)
    except AggregationUnsupported as exc:
        out["reason"] = str(exc)
        return out
    out["aggregation"] = spec_a
    if spec_a != spec_b:
        out["reason"] = "the aggregation changed; only edits of the base selection are lifted"
        return out
    ra, rb = compile_rule(base_a, "a"), compile_rule(base_b, "b")
    event = analyses.diff(ra, rb, cfg)
    out["base_verdict"] = event["verdict"]
    lost, gained = event["lost_detections"]["status"], event["new_matches"]["status"]
    profile = analyses._profile(cfg)
    statuses = {}
    for name, status, gain, lose, gdoc, ldoc in (("lost_detections", lost, ra, rb, base_a, base_b),
                                                ("new_matches", gained, rb, ra, base_b, base_a)):
        if status == UNSAT:
            statuses[name] = {"status": UNSAT}          # T-AGG (2)
            continue
        if status != SAT:
            statuses[name] = {"status": UNKNOWN, "reasons": event[name].get("reasons", [])}
            continue
        st, stream, why = _stream_witness(gain, lose, spec_a, cfg)
        if st == SAT:
            fired_g = stream_alerts(gdoc, spec_a, stream, semantic_profile=profile)
            fired_l = stream_alerts(ldoc, spec_a, stream, semantic_profile=profile)
            if fired_g and fired_l == set():
                statuses[name] = {"status": SAT, "witness_stream": stream, "witness_confirmed": True}
                continue
            why = "stream replay did not confirm the witness"
        statuses[name] = {"status": UNKNOWN, "reasons": [why or "no stream witness"]}
    out.update(statuses)
    st = (statuses["lost_detections"]["status"], statuses["new_matches"]["status"])
    out["verdict"] = {(UNSAT, UNSAT): "EQUIVALENT", (UNSAT, SAT): "BROADENED", (SAT, UNSAT): "NARROWED",
                      (SAT, SAT): "CHANGED"}.get(st, "UNDETERMINED")
    return out
