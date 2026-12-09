"""ruleproof command line.

  ruleproof check       RULES...            satisfiability, dead identifiers
  ruleproof exclusions  RULES... [--profile P]  can each exclusion hide a real hit, and at what attacker level
  ruleproof diff        OLD NEW             semantic change impact (EQUIVALENT/BROADENED/NARROWED/CHANGED)
  ruleproof harden      RULES... [--evidence EVENTS] [--out DIR]   proof-checked exclusion repairs
  ruleproof replay      RULES... --events EVENTS   alerts / suppressions on a JSONL event log
  ruleproof xcheck      RULES...            pySigma sqlite backend vs reference semantics

RULES may be files or directories (searched recursively for *.yml / *.yaml).
EVENTS is JSON Lines (optionally .gz) of flat field->value objects.
Output: human text (default), --json, or --sarif (check, exclusions, diff).
Exit status: 0 completed, 1 verified findings, 2 usage or input error, 3 undetermined.
"""
from __future__ import annotations
import argparse, gzip, json, math, os, sys
from collections import defaultdict
from decimal import Decimal
from tempfile import NamedTemporaryFile

from . import __version__
from . import analyses as A
from . import matcher
from .semantics import PROFILES, SCALAR
from .limits import wall_limit, WallTimeout
from .text import json_safe, printable
from .sigma import load_rules, load_yaml_docs, dump_rules, Rule
from . import clear_caches

FINDING = {
    "check": lambda r: (r.get("rule_satisfiable", {}).get("status") == "UNSAT" or bool(r.get("unsatisfiable_identifiers"))
                        or bool(r.get("redundant_identifiers"))),
    "exclusions": lambda r: str(r.get("verdict", "")).startswith("EVADABLE"),
    "diff": lambda r: r.get("lost_detections", {}).get("status") == "SAT",
}


def _incomplete(kind, row):
    if row.get("error"):
        return True
    if kind == "check":
        return (row.get("rule_satisfiable", {}).get("status") == "UNKNOWN"
                or bool(row.get("undetermined_identifiers")) or bool(row.get("redundancy_incomplete")))
    return row.get("verdict") == "UNDETERMINED"


def _timeout_row(kind, path):
    row = {"path": path, "error": "wall-clock timeout"}
    if kind == "check":
        row["rule_satisfiable"] = {"status": "UNKNOWN", "reasons": [row["error"]]}
    elif kind == "harden":
        row.update(accepted=False, why=row["error"], no_lost_detections="UNKNOWN")
    else:
        row["verdict"] = "UNDETERMINED"
    return row


def _iter_paths(paths):
    """Rule files named on the command line, and regular .yml/.yaml files found by walking the
    named directories. The walk skips symbolic links: a link in a repository (for example from a
    pull request) could otherwise point at a local secret, which would reach the report."""
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs.sort()
                for f in sorted(files):
                    full = os.path.join(root, f)
                    if f.lower().endswith((".yml", ".yaml")) and not os.path.islink(full) and os.path.isfile(full):
                        yield full
        else:
            yield p


def _rules(paths, seconds):
    for p in _iter_paths(paths):
        try:
            with wall_limit(seconds):
                rules = load_rules(p)
        except WallTimeout:
            rules = [Rule(path=p, doc={}, error="wall-clock timeout while loading")]
        for r in rules:
            clear_caches()          # bound memory: the previous rule's automata are no longer needed
            yield r


MAX_EVENT_LINE = 1_048_576
MAX_EVENTS = 2_000_000


def _loaded_events(path, limit=None):
    """Read a whole event file into memory, refusing files with more than `limit` events."""
    limit = limit or MAX_EVENTS
    events = []
    for event in _events(path):
        if len(events) >= limit:
            raise ValueError(f"event file has more than {limit:,} events; raise --max-events or split it")
        events.append(event)
    return events


def _events(path):
    """Bounded JSON Lines reader: one object per line, at most 1 MiB per line."""
    op = gzip.open if path.endswith(".gz") else open
    with op(path, "rt", encoding="utf-8") as fh:
        number = 0
        while True:
            line = fh.readline(MAX_EVENT_LINE + 1)
            if not line:
                return
            number += 1
            if len(line) > MAX_EVENT_LINE:
                raise ValueError(f"event line {number} exceeds {MAX_EVENT_LINE} characters")
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line, parse_float=Decimal, parse_constant=_invalid_constant,
                                   object_pairs_hook=_unique_event_keys)
            except RecursionError as exc:
                raise ValueError(f"event line {number} is nested too deeply") from exc
            except ValueError as exc:
                raise ValueError(f"event line {number}: {exc}") from exc
            if not isinstance(event, dict):
                raise ValueError(f"event line {number} is not a JSON object")
            yield event


def _invalid_constant(value):
    raise ValueError(f"non-finite JSON number {value}")


def _unique_event_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON event key")
    return result


def _cfg(a, deadline):
    return {"max_nodes": a.max_nodes, "max_product_states": a.max_states,
            "profile": getattr(a, "profile", None), "deadline": deadline,
            "semantic_profile": a.semantic_profile}


def _analyse(a, kind, path, callback):
    try:
        with wall_limit(a.rule_seconds) as deadline:
            return callback(_cfg(a, deadline))
    except WallTimeout:
        return dict(_timeout_row(kind, path), semantic_profile=a.semantic_profile)


# ---------------------------------------------------------------------------- text output
def _u(value):
    """One untrusted field on one line: line breaks are escaped, undecodable path bytes are shown
    as backslash escapes. Control and bidirectional characters are escaped by _SafeText."""
    text = printable(value)
    return text.replace("\r", "\\r").replace("\n", "\\n")


def _title(value, width=70):
    text = _u(value)
    return text if len(text) <= width else text[:width - 1] + "…"


def _label(r, *keys, width=70):
    """A row's title, or its path when it has none (load errors, timeouts). A long path keeps
    its end, where the file name is."""
    for key in keys:
        if r.get(key):
            return _title(r[key], width)
    path = _u(r.get("path") or r.get("b") or "")
    return path if len(path) <= width else "…" + path[-(width - 1):]


def _reasons(values):
    return "; ".join(_u(v) for v in values)


def _txt_check(r):
    s = r.get("rule_satisfiable", {})
    line = f"{_label(r, 'rule')}: rule {s.get('status')}"
    if r.get("unsatisfiable_identifiers"):
        line += f"; dead identifiers: {', '.join(_u(x) for x in r['unsatisfiable_identifiers'])}"
    for name, kind in (r.get("redundant_identifiers") or {}).items():
        line += f"\n  redundant identifier {_u(name)}: {A.REDUNDANCY[kind]}"
    if r.get("redundancy_incomplete"):
        line += "\n  redundant-identifier analysis incomplete within its time share (other results unaffected)"
    if r.get("error"):
        line += f"; error: {_u(r['error'])}"
    elif s.get("status") == "UNKNOWN":
        line += f" ({_reasons(s.get('reasons', []))})"
    return line


def _txt_excl(r):
    scope = f" (profile {r['profile']})" if r.get("profile") else ""
    out = [f"{_label(r, 'rule')}: {r.get('verdict')}{scope}"]
    for key in ("error", "profile_error"):
        if r.get(key):
            out.append(f"  {_u(r[key])}")
    if r.get("suppression_result", {}).get("status") == "UNKNOWN":
        out.extend(f"  {_u(reason)}" for reason in r["suppression_result"].get("reasons", ()))
    if r.get("lowest_unrefuted_level") and (r.get("verdict") == "UNDETERMINED"
                                            or str(r.get("verdict")).startswith("POSSIBLY")):
        out.append(f"  lowest attacker level not refuted by the capability bound: {r['lowest_unrefuted_level']}")
    for b in r.get("branches", []):
        st = b["suppresses_hits"]["status"]
        cap = b.get("capability")
        w = b.get("evasion_witness") or b["suppresses_hits"].get("witness")
        witnessed = b.get("witnessed_level")
        possible = b.get("possible_level")
        out.append(f"  - {_u(b['branch'])}: {'suppresses hits' if st == 'SAT' else 'cannot suppress any hit' if st == 'UNSAT' else 'undetermined'}"
                   + (f", lowest attacker level {cap}" if cap else "")
                   + (f", catalogue witness at {witnessed}" if witnessed and not cap else "")
                   + (f", possible at {possible} (within the capability bound, outside the catalogue)"
                      if possible else "")
                   + ("; minimum undetermined" if witnessed and not cap else "")
                   + (f"\n      e.g. {_dumps(w)}" if w is not None and st == "SAT" else "")
                   + (f"\n      bound witness at {possible}: {_dumps(b['possible_witness'])}"
                      if possible and b.get("possible_witness") is not None else ""))
    return "\n".join(out)


def _txt_diff(r):
    out = [f"{_label(r, 'title')}: {r.get('verdict')}"]
    if r.get("error"):
        out.append(f"  {_u(r['error'])}")
    change = r.get("logsource_change")
    if change:
        out.append(f"  logsource changed from {_u(_dumps(change['before'], default=str))} to "
                   f"{_u(_dumps(change['after'], default=str))}; detection logic alone: {change['detection_logic']}")
    agg = r.get("aggregation")
    if agg:
        out.append(f"  aggregation: {_u(r.get('verdict_basis') or agg.get('reason', 'undetermined'))}")
    contract = r.get("contract")
    if contract:
        if r.get("verdict_basis"):
            out.append(f"  verdict holds under the deployment contract {_u(contract['contract'])}")
        else:
            out.append(f"  contract {_u(contract['contract'])}: {_u(contract.get('reason', 'undetermined'))}")
    for k in ("lost_detections", "new_matches"):
        v = r.get(k) or {}
        if v.get("status") == "SAT" and v.get("witness_stream"):
            stream = v["witness_stream"]
            out.append(f"  {k.replace('_', ' ')}: a window of {len(stream)} events, e.g. {_u(_dumps(stream[0]))}")
        elif v.get("status") == "SAT":
            out.append(f"  {k.replace('_', ' ')}: e.g. {_dumps(v.get('witness'))}")
        elif v.get("status") == "UNKNOWN":
            out.append(f"  {k.replace('_', ' ')}: UNKNOWN ({_reasons(v.get('reasons', []))})")
    return "\n".join(out)


# ---------------------------------------------------------------------------- SARIF
def _uri(path):
    """A SARIF artifact URI: forward slashes, percent-encoded (spaces, '#', '%', undecodable bytes)."""
    from urllib.parse import quote, quote_from_bytes
    text = str(path)
    if os.sep != "/":
        text = text.replace(os.sep, "/")
    try:
        return quote_from_bytes(os.fsencode(text), safe="/:")
    except (UnicodeEncodeError, ValueError):
        return quote(printable(text), safe="/:")


def _dumps(obj, **kw):
    return json.dumps(json_safe(obj), **kw)


def _sarif(kind, results):
    rules = {"check": ("RP001", "Unsatisfiable rule or dead search identifier"),
             "exclusions": ("RP002", "Exclusion suppresses a hit with a catalogued low-capability event"),
             "diff": ("RP003", "Rule change loses detections")}
    rid, desc = rules[kind]
    res = []
    for r in results:
        msg = {"check": _txt_check, "exclusions": _txt_excl, "diff": _txt_diff}[kind](r)
        loc = r.get("path") or r.get("b")
        possible = kind == "exclusions" and str(r.get("verdict", "")).startswith("POSSIBLY_EVADABLE")
        dead = kind != "check" or r.get("rule_satisfiable", {}).get("status") == "UNSAT" or bool(r.get("unsatisfiable_identifiers"))
        for rule_id, show, level in ((rid, FINDING[kind](r) and dead, "warning"), ("RP004", _incomplete(kind, r), "warning"),
                                     ("RP005", possible, "note"),
                                     ("RP008", kind == "check" and bool(r.get("redundant_identifiers")), "warning")):
            if show:
                res.append({"ruleId": rule_id, "level": level, "message": {"text": _sarif_text(msg)},
                            "properties": {"semanticProfile": r.get("semantic_profile", SCALAR)},
                            "locations": [{"physicalLocation": {"artifactLocation": {"uri": _uri(loc)}}}] if loc else []})
    return {"version": "2.1.0", "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
            "runs": [{"tool": {"driver": {"name": "ruleproof", "version": __version__,
                                          "rules": [{"id": rid, "shortDescription": {"text": desc}},
                                                    {"id": "RP004", "shortDescription": {"text": "Analysis undetermined"}},
                                                    {"id": "RP005", "shortDescription": {"text": "Exclusion reachable within the capability bound without a catalogued witness"}},
                                                    {"id": "RP008", "shortDescription": {"text": "Search identifier never changes whether the rule matches"}}]}},
                      "results": res}]}


def _emit(a, kind, results, txt):
    if a.sarif:
        print(_dumps(_sarif(kind, results), indent=1, default=str))
    elif a.json:
        print(_dumps(results, indent=1, default=str))
    else:
        for r in results:
            print(f"[{a.semantic_profile}] {txt(r)}")
    if any(_incomplete(kind, r) for r in results):
        return 3
    return 1 if any(FINDING[kind](r) for r in results) and not a.no_fail else 0


# ---------------------------------------------------------------------------- commands
def _isolated(a):
    return getattr(a, "jobs", 1) > 1 or getattr(a, "memory_mib", None) is not None


def _pooled(a, kind, extra=None):
    """Run the analysis in isolated worker processes (--jobs / --memory-mib)."""
    from . import workers
    if a.memory_mib is not None:
        try:
            import resource  # noqa: F401 - availability check only
        except ImportError as exc:
            raise ValueError("--memory-mib requires address-space limits on this platform") from exc
    return workers.run(list(_iter_paths(a.rules)), kind, _cfg(a, None), jobs=max(1, a.jobs),
                       seconds=a.rule_seconds, memory_mib=a.memory_mib, extra=extra)


def cmd_check(a):
    if _isolated(a):
        rows = _pooled(a, "check")
    else:
        rows = [_analyse(a, "check", r.path, lambda cfg: A.check(r, cfg)) for r in _rules(a.rules, a.rule_seconds)]
    return _emit(a, "check", rows, _txt_check)


def cmd_exclusions(a):
    if _isolated(a):
        rows = _pooled(a, "exclusions")
    else:
        rows = [_analyse(a, "exclusions", r.path, lambda cfg: A.exclusions(r, cfg))
                for r in _rules(a.rules, a.rule_seconds)]
    return _emit(a, "exclusions", rows, _txt_excl)


def cmd_diff(a):
    def compare(cfg):
        old, new = load_rules(a.old), load_rules(a.new)
        if len(old) != 1 or len(new) != 1:
            raise ValueError("diff needs exactly one rule per file")
        result = A.diff(old[0], new[0], cfg)
        if result["verdict"] == "UNDETERMINED" and any(
                r.error and ("pipe" in r.error or "timeframe" in r.error) for r in (old[0], new[0])):
            from . import aggregation
            lifted = aggregation.diff(old[0].doc, new[0].doc, cfg)
            result["aggregation"] = lifted
            if lifted["verdict"] != "UNDETERMINED":
                result.update(verdict=lifted["verdict"], verdict_basis="aggregation stream model (T-AGG)",
                              lost_detections=lifted["lost_detections"], new_matches=lifted["new_matches"])
        if getattr(a, "logsource_contract", None) and result.get("logsource_changed"):
            from .contracts import diff_under_contract
            under = diff_under_contract(old[0].doc, new[0].doc, a.logsource_contract, cfg)
            result["contract"] = under
            if under["verdict"] != "UNDETERMINED":
                result.update(verdict=under["verdict"], verdict_basis=f"contract {a.logsource_contract}",
                              lost_detections=under["lost_detections"], new_matches=under["new_matches"])
        return result

    return _emit(a, "diff", [_analyse(a, "diff", a.new, compare)], _txt_diff)


def cmd_harden(a):
    evs = _loaded_events(a.evidence, a.max_events) if a.evidence else None
    out = []
    files = defaultdict(list)
    changed = set()
    for r in _rules(a.rules, a.rule_seconds):
        def repair(cfg):
            if evs is not None:
                return A.harden_from_evidence(r, evs, cfg)
            return A.harden(r, cfg)

        res = _analyse(a, "harden", r.path, repair)
        out.append(res)
        if a.out:
            accepted = [p["hardened_rule"] for p in (res, *res.get("proposals", [])) if p.get("accepted")]
            if accepted:
                changed.add(r.path)
            files[r.path].append(accepted[0] if accepted else r.doc)
    outputs = {}
    for path in sorted(changed):
        target = os.path.join(a.out, os.path.basename(path))
        if target in outputs or os.path.lexists(target):
            raise ValueError(f"repair output already exists or collides: {target}")
        content = dump_rules(files[path])
        if load_yaml_docs(content) != files[path]:
            raise ValueError(f"repair output changed during YAML round trip: {target}")
        outputs[target] = content
    for target, content in outputs.items():
        os.makedirs(a.out, exist_ok=True)
        temporary = NamedTemporaryFile(mode="w", encoding="utf-8", dir=a.out, delete=False)
        try:
            with temporary:
                temporary.write(content)
            os.link(temporary.name, target)
        finally:
            os.unlink(temporary.name)
    if a.json:
        print(_dumps(out, indent=1, default=str))
    else:
        for res in out:
            props = [res] if "accepted" in res else res.get("proposals", [])
            for p in props:
                tag = f"ACCEPTED ({a.semantic_profile} engine verified detection preservation)" if p.get("accepted") else f"rejected: {p.get('why')}"
                print(f"{res.get('rule','')[:60]}: {tag}"
                      + (f"; exclusion verdict {p.get('exclusion_verdict_before')} -> {p.get('exclusion_verdict_after')}" if p.get("accepted") else ""))
                if a.show_patch and p.get("patch"):
                    print(p["patch"], end="")
                fp = p.get("false_positive_impact") if p.get("accepted") else None
                if fp:
                    print("  alerts on previously excluded events, e.g. " + _dumps(fp.get("example"))
                          + (f"; benign replay: {fp['benign_new_alerts']} new alerts in {fp['benign_events']} events"
                             if fp.get("measured") else "; false-positive impact not measured (no benign events supplied)"))
    return 3 if any(p.get("error") or p.get("no_lost_detections") == "UNKNOWN"
                    or p.get("newly_detected", {}).get("status") == "UNKNOWN"
                    for row in out for p in (row, *row.get("proposals", []))) else 0


def _txt_repair(r):
    out = [f"{_label(r, 'rule')}: {r.get('decision')}"
           + (f" (recommended: {r['recommended']})" if r.get("recommended") else "")
           + (f" (least alerting beneficial candidate: {r['suggested']})" if r.get("suggested") else "")]
    if r.get("frontier"):
        out.append("  benefit/alert frontier: " + ", ".join(r["frontier"]))
    base = r.get("baseline") or {}
    if base:
        out.append(f"  baseline exclusion verdict {base.get('verdict')}; catalogue witnesses "
                   + ", ".join(f"{k}@{v}" for k, v in base.get("witnessed_levels", {}).items()))
    splits = r.get("splits")
    if splits:
        out.append(f"  benign split by {splits['time_field']}: train {splits['train']}, "
                   f"validation {splits['validation']} (selection), held-out test {splits['test']} (report only)")
    for c in r.get("candidates", []):
        proofs = c["proofs"]
        line = (f"  - {c['id']}: preservation {proofs['preservation']}, confinement {proofs['confinement']}, "
                f"effect {proofs['effect']}")
        benefit = c.get("defensive_benefit")
        if benefit:
            levels = ", ".join(f"{k} {v['before']}->{v['after']}" for k, v in benefit["branch_levels"].items())
            line += f"\n      catalogue evasion levels: {levels}; closes catalogued evasion: {benefit['closes_catalogued_evasion']}"
            exposure = benefit.get("catalogue_exposure")
            if exposure:
                line += "\n      catalogued abusable values still excluded: " + ", ".join(
                    f"{level} {e['before']}->{e['after']}" for level, e in exposure.items())
            for name in ("train", "validation", "held_out_test"):
                b = c["benign"][name]
                bound = b["new_alert_rate_upper_95"]
                line += (f"\n      {name}: {b['new_alerts']} new alerts, {b['suppression_kept']}/{b['originally_suppressed']}"
                         f" benign suppressions kept" + (f", rate bound {bound:.3f}" if bound is not None else ""))
            if c.get("pareto_optimal"):
                line += "\n      on the benefit/alert frontier"
        elif proofs.get("why"):
            line += f" ({proofs['why']})"
        out.append(line)
    out.extend(f"  {reason}" for reason in r.get("reasons", []))
    return "\n".join(out)


def cmd_repair(a):
    from . import repair as R
    fractions = tuple(float(x) for x in a.split.split(","))
    rows = []
    if _isolated(a) and not a.accept:
        rows = _pooled(a, "repair", extra={"benign": a.benign, "max_events": a.max_events, "fractions": fractions, "time_field": a.time_field,
                                           "max_alert_rate": a.max_alert_rate, "profile": a.profile})
    events = _loaded_events(a.benign, a.max_events) if a.benign and not rows else []
    for rule in ([] if rows else _rules(a.rules, a.rule_seconds)):
        try:
            with wall_limit(a.rule_seconds) as deadline:
                row = R.review(rule, events, _cfg(a, deadline), a.profile, fractions=fractions,
                               time_field=a.time_field, max_alert_rate=a.max_alert_rate)
        except WallTimeout:
            row = {"rule": rule.title, "path": rule.path, "decision": "ABSTAIN", "candidates": [],
                   "reasons": ["wall-clock timeout"], "error": "wall-clock timeout"}
        rows.append(row)
    if a.accept:
        if not a.out or len(rows) != 1:
            raise ValueError("--accept needs --out and exactly one rule")
        chosen = next((c for c in rows[0]["candidates"] if c["id"] == a.accept), None)
        if chosen is None or not chosen["proofs"].get("proven"):
            raise ValueError(f"candidate {a.accept!r} is not a proven repair candidate")
        target = os.path.join(a.out, os.path.basename(rows[0]["path"]))
        content = dump_rules([chosen["document"]])
        if load_yaml_docs(content) != [chosen["document"]]:
            raise ValueError("repair output changed during YAML round trip")
        os.makedirs(a.out, exist_ok=True)
        with open(target, "x", encoding="utf-8") as stream:
            stream.write(content)
        rows[0]["written"] = {"candidate": a.accept, "path": target,
                              "against_recommendation": rows[0].get("recommended") != a.accept}
        from . import certificate as CERT
        try:
            proof = CERT.certify([rows[0]["path"], target], "subsumes", semantic_profile=a.semantic_profile)
            CERT.verify(json.loads(CERT.serialize(proof)), [rows[0]["path"], target], semantic_profile=a.semantic_profile)
            proof_path = target + ".preservation.json"
            with open(proof_path, "x", encoding="utf-8") as stream:
                stream.write(CERT.serialize(proof))
            rows[0]["written"]["preservation_certificate"] = {"path": proof_path, "schema": proof["schema"]}
        except (CERT.CertificateError, OSError) as exc:
            rows[0]["written"]["preservation_certificate"] = {"unavailable": str(exc)}
    if a.json:
        print(_dumps(rows, indent=1, default=str))
    else:
        for row in rows:
            print(_txt_repair(row))
            for c in row.get("candidates", []):
                if c.get("patch") and (a.show_patch or c["id"] == row.get("recommended")):
                    print(c["patch"], end="")
            if row.get("written"):
                w = row["written"]
                print(f"  wrote {w['candidate']} to {w['path']}"
                      + (" (analyst choice differs from the recommendation)" if w["against_recommendation"] else ""))
                c = w["preservation_certificate"]
                print(f"  preservation certificate verified by the separate checker: {c['path']}" if "path" in c
                      else f"  no independent preservation certificate: {c['unavailable']}")
    return 3 if any(r.get("error") or any(c["proofs"].get(k) == "UNKNOWN" for c in r.get("candidates", [])
                                          for k in ("preservation", "confinement", "effect")) for r in rows) else 0


def cmd_replay(a):
    rules = list(_rules(a.rules, a.rule_seconds))
    stats = [{"rule": r.title, "path": r.path, "id": r.rid, "alerts": 0, "suppressed": 0,
              "undecided": 0, **({"error": r.error} if not r.ok else {})} for r in rules]
    n = 0
    for ev in _events(a.events):
        n += 1
        for r, s in zip(rules, stats):
            try:
                with wall_limit(a.rule_seconds):
                    v = matcher.evaluate(r.doc, ev, semantic_profile=a.semantic_profile) if r.ok else None
                    sh = matcher.evaluate(r.doc, ev, shadow=True, semantic_profile=a.semantic_profile) if v is False else False
            except WallTimeout:
                v, sh = None, None
            if v is None:
                s["undecided"] += 1
            elif v:
                s["alerts"] += 1
            elif sh is True:
                s["suppressed"] += 1
            elif sh is None:
                s["undecided"] += 1
    if a.json:
        print(_dumps({"events": n, "rules": stats, "semantic_profile": a.semantic_profile}, indent=1))
    else:
        print(f"[{a.semantic_profile}] {n} events")
        for s in stats:
            print(f"{_title(s['rule'])}: {s['alerts']} alerts, {s['suppressed']} suppressed by exclusions"
                  + (f", {s['undecided']} undecided" if s["undecided"] else ""))
    return 3 if any(s["undecided"] or s.get("error") for s in stats) else 0


def cmd_xcheck(a):
    try:
        from .pipeline import load
        from .xcheck import one

        try:
            with wall_limit(a.rule_seconds):
                pipeline = load(a.pipeline) if a.pipeline else None
        except (ValueError, WallTimeout) as exc:
            row = {"title": "", "path": a.pipeline, "skip": str(exc),
                   "semantic_profile": a.semantic_profile}
            print(_dumps([row]) if a.json else f"UNDETERMINED {exc}")
            return 3
        rows = [row for p in _iter_paths(a.rules)
                for row in one(p, a.rule_seconds, semantic_profile=a.semantic_profile, pipeline=pipeline)]
    except ImportError as e:
        print(f"xcheck needs pySigma and pySigma-backend-sqlite: {e}", file=sys.stderr)
        return 2
    bad = 0
    incomplete = sum(bool(row.get("skip") or row.get("undecided_events") or row.get("undetermined_queries")
                          or any(row.get(mode, {}).get("skip") for mode in ("portable", "unicode")))
                     for row in rows)
    if a.json:
        print(_dumps(rows, indent=1, default=str))
    for row in rows:
        for mode in ("portable", "unicode"):
            m = row.get(mode) or {}
            if m.get("disagreements"):
                bad += 1
                if not a.json:
                    print(f"{row['title'][:60]} [{mode}]: {m['disagreements']} disagreement(s), e.g. {_dumps(m['examples'][0])}")
    if not a.json:
        print(f"{len(rows)} rules, {bad} rule/mode pairs with disagreements, {incomplete} incomplete checks")
    if incomplete:
        return 3
    return 1 if bad and not a.no_fail else 0


POLICY_KEYS = {"semantic_profile", "on_unknown", "on_findings", "exclusions", "pathspec", "rule_seconds",
               "memory_mib", "max_changes", "max_nodes", "max_states"}


def _given_options(parser, argv):
    """Destinations the user set on the command line, found by re-parsing with every default
    suppressed (so abbreviations and --opt=value forms count, and a value equal to the default
    still counts as explicit)."""
    import copy
    quiet = copy.deepcopy(parser)
    for action in quiet._actions:
        action.default = argparse.SUPPRESS
    namespace, _ = quiet.parse_known_args(argv)
    return set(vars(namespace))


def _apply_policy(a, given):
    """Merge a YAML review policy. Options given on the command line take precedence."""
    if not a.config:
        return {}
    with open(a.config, "rb") as stream:
        data = stream.read(65_537)
    if len(data) > 65_536:
        raise ValueError("policy file exceeds 64 KiB")
    docs = load_yaml_docs(data.decode("utf-8"))
    policy = (docs[0] or {}).get("review", {}) if len(docs) == 1 and isinstance(docs[0], dict) else None
    if not isinstance(policy, dict) or policy.keys() - POLICY_KEYS:
        raise ValueError(f"policy must be a mapping under 'review' with keys {sorted(POLICY_KEYS)}")
    checks = {"semantic_profile": lambda v: v in PROFILES, "on_unknown": lambda v: v in ("fail", "report"),
              "on_findings": lambda v: v in ("fail", "report"), "exclusions": lambda v: type(v) is bool,
              "pathspec": lambda v: isinstance(v, list) and all(isinstance(x, str) and x for x in v),
              # The policy loader reads decimals as Decimal (2.5 is a valid budget).
              "rule_seconds": lambda v: type(v) in (int, float, Decimal) and 0 < v <= 3600}
    for key, value in policy.items():
        ok = checks.get(key, lambda v: type(v) is int and v > 0)(value)
        if not ok:
            raise ValueError(f"invalid policy value for {key}")
        attr = {"on_findings": "no_fail", "max_states": "max_states"}.get(key, key)
        if attr not in given and not (key == "on_findings" and "on_findings" in given):
            if isinstance(value, Decimal):
                value = float(value)
            setattr(a, attr, (value == "report") if key == "on_findings" else value)
    return policy


def _txt_review(row):
    path = _u(row.get("path") or "repository")
    line = f"{path}: {row.get('verdict')}"
    if row.get("error"):
        line += f" ({_u(row['error'])})"
    lost = row.get("lost_detections") or {}
    if lost.get("status") == "SAT" and lost.get("witness") is not None:
        line += f"\n  lost detection, e.g. {_dumps(lost['witness'])}"
    change = row.get("exclusion_change") or {}
    if change:
        line += f"\n  exclusions {change.get('before')} -> {change.get('after')}"
        if change.get("regressed"):
            line += (f"; new catalogued evasion at {change.get('level')} through {change.get('branch')}"
                     f", e.g. {_dumps(change.get('evasion_witness'))}")
    return line


def cmd_review(a):
    from .review import run
    policy = _apply_policy(a, getattr(a, "_given", set()))
    if getattr(a, "on_findings", None):
        a.no_fail = a.on_findings == "report"

    if a.memory_mib is not None:
        try:
            from resource import RLIMIT_AS  # noqa: F401 - availability check only
        except ImportError as exc:
            raise ValueError("--memory-mib requires address-space limits on this platform") from exc
    memory = a.memory_mib if a.memory_mib is not None else (512 if sys.platform.startswith("linux") else None)
    result = run(a.repo, a.base, a.head, dict(_cfg(a, None), exclusions=a.exclusions), seconds=a.rule_seconds,
                 memory_mib=memory, max_changes=a.max_changes, pathspecs=a.pathspec)
    rows = result["findings"]
    for row in rows:
        row.setdefault("semantic_profile", a.semantic_profile)
    incomplete = any(_incomplete("diff", row) or (row.get("rule_satisfiable") and _incomplete("check", row))
                     or (row.get("exclusion_change") or {}).get("undetermined") for row in rows)
    regressed = [row for row in rows if (row.get("exclusion_change") or {}).get("regressed")]
    findings = any(FINDING["diff"](row) or FINDING["check"](row) for row in rows) or bool(regressed)
    result["policy"] = {"on_unknown": a.on_unknown, "on_findings": "report" if a.no_fail else "fail",
                        "exclusions": a.exclusions, "config": a.config, "config_keys": sorted(policy)}
    if a.sarif:
        sarif = _sarif("diff", [row for row in rows if "rule_satisfiable" not in row])
        checks = _sarif("check", [row for row in rows if row.get("rule_satisfiable")])
        sarif["runs"].extend(checks["runs"])
        sarif["runs"][0]["tool"]["driver"]["rules"].append(
            {"id": "RP006", "shortDescription": {"text": "Change introduces a catalogued low-capability exclusion evasion"}})
        for row in regressed:
            sarif["runs"][0]["results"].append({
                "ruleId": "RP006", "level": "warning", "message": {"text": _sarif_text(_txt_review(row))},
                "locations": [{"physicalLocation": {"artifactLocation": {"uri": _uri(row["path"])}}}] if row.get("path") else []})
        for row in rows:
            if (row.get("exclusion_change") or {}).get("undetermined") and not _incomplete("diff", row):
                sarif["runs"][0]["results"].append({
                    "ruleId": "RP004", "level": "warning",
                    "message": {"text": _sarif_text("exclusion analysis undetermined: " + _txt_review(row))},
                    "locations": [{"physicalLocation": {"artifactLocation": {"uri": _uri(row["path"])}}}] if row.get("path") else []})
        for run_result in sarif["runs"]:
            run_result["properties"] = {key: result[key] for key in
                                        ("base", "head", "semantic_profile", "policy", "budget", "pathspecs")}
        print(_dumps(sarif))
    elif a.json:
        print(_dumps(result, indent=2))
    else:
        print(f"[{a.semantic_profile}] {result['changed_files']} changed rule files")
        for row in rows:
            print(_txt_review(row))
    if incomplete and a.on_unknown == "fail":
        return 3
    return 1 if findings and not a.no_fail else 0


def cmd_overlap(a):
    from . import overlap as O
    rules = list(_rules(a.rules, a.rule_seconds))
    try:
        with wall_limit(a.total_seconds):
            result = O.overlap(rules, _cfg(a, None), pair_seconds=a.pair_seconds)
    except WallTimeout:
        print(f"ruleproof: overlap analysis exceeded --total-seconds {a.total_seconds:g}; undetermined",
              file=sys.stderr)
        return 3
    if a.certify:
        O.attach_certificates(result["findings"], semantic_profile=a.semantic_profile, seconds=a.rule_seconds)
    findings = result["findings"]
    if a.sarif:
        results = [{"ruleId": "RP007", "level": "warning" if f["kind"] in ("duplicate", "redundant") else "note",
                    "message": {"text": _sarif_text(_txt_overlap(f))},
                    "properties": {"kind": f["kind"], "by": f["by"]["path"], "semanticProfile": a.semantic_profile},
                    "locations": [{"physicalLocation": {"artifactLocation": {"uri": _uri(f["rule"]["path"])}}}]}
                   for f in findings]
        print(_dumps({"version": "2.1.0", "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
                          "runs": [{"tool": {"driver": {"name": "ruleproof", "version": __version__, "rules": [
                              {"id": "RP007", "shortDescription": {"text": "Rule is subsumed by or duplicates another rule"}}]}},
                              "results": results, "properties": {"stats": result["stats"]}}]}))
    elif a.json:
        print(_dumps(result, indent=1, default=str))
    else:
        st = result["stats"]
        print(f"[{a.semantic_profile}] {st['rules']} rules in {st['scopes']} logsource scopes; {st['pairs']:,} ordered pairs, "
              f"{st['refuted_by_witness']:,} refuted by a replayed witness, {st['solver_pairs']:,} sent to the solver, "
              f"{st['undetermined']} undetermined"
              + "".join(f"; {n} skipped ({k})" for k, n in sorted(st["skipped"].items())))
        for f in findings:
            print(_txt_overlap(f))
    if _overlap_incomplete(result):
        return 3
    return 1 if any(f["kind"] in ("duplicate", "redundant") for f in findings) and not a.no_fail else 0


def _overlap_incomplete(result):
    skipped = result["stats"]["skipped"]
    return result["stats"]["undetermined"] > 0 or any(skipped.get(k) for k in
                                                       ("undetermined", "unsupported", "witness not replayed"))


def _txt_overlap(f):
    line = (f"{_u(f['rule']['path'])}: {f['kind'].upper()} by {_u(f['by']['path'])} "
            f"({_u(f['rule'].get('level'))} within {_u(f['by'].get('level'))}): {f['meaning']}")
    for c in f.get("certificate", []):
        line += "\n  certificate " + ("verified independently" if c["verified"] else f"unavailable: {_u(c['reason'])}")
    return line


def cmd_assure(a):
    """Run check, exclusions and overlap on one rule set and write one assurance report."""
    from . import certificate as CERT, overlap as O, report as REPORT
    if _isolated(a):
        check_rows, exclusion_rows = _pooled(a, "check"), _pooled(a, "exclusions")
    else:
        check_rows = [_analyse(a, "check", r.path, lambda cfg: A.check(r, cfg)) for r in _rules(a.rules, a.rule_seconds)]
        exclusion_rows = [_analyse(a, "exclusions", r.path, lambda cfg: A.exclusions(r, cfg, a.profile))
                          for r in _rules(a.rules, a.rule_seconds)]
    overlap_result = None
    if not a.no_overlap:
        try:
            with wall_limit(a.total_seconds):
                overlap_result = O.overlap(list(_rules(a.rules, a.rule_seconds)), _cfg(a, None),
                                           pair_seconds=a.pair_seconds)
        except WallTimeout:
            overlap_result = {"findings": [], "stats": {"undetermined": 1, "skipped": {}},
                              "undetermined_pairs": [{"rule": "(all)", "by": "(all)", "reason": "--total-seconds exceeded"}]}
    certificates = {}
    if not a.no_certify:
        for row in check_rows:
            if (row.get("rule_satisfiable") or {}).get("status") == "UNSAT" and row.get("path"):
                try:
                    with wall_limit(a.rule_seconds):
                        proof = CERT.certify([row["path"]], "unsat", semantic_profile=a.semantic_profile)
                        CERT.verify(json.loads(CERT.serialize(proof)), [row["path"]],
                                    semantic_profile=a.semantic_profile, claim="unsat")
                    certificates[row["path"]] = {"verified": True, "schema": proof["schema"]}
                except WallTimeout:
                    certificates[row["path"]] = {"verified": False, "reason": "certificate timeout"}
                except (CERT.CertificateError, OSError, RecursionError) as exc:
                    certificates[row["path"]] = {"verified": False, "reason": str(exc)}
        if overlap_result is not None and overlap_result["findings"]:
            O.attach_certificates(overlap_result["findings"], semantic_profile=a.semantic_profile,
                                  seconds=a.rule_seconds)
    scope = {"inputs": list(a.rules), "rules": len(check_rows), "semantic_profile": a.semantic_profile,
             "threat_profile": a.profile or "built-in profile chosen by logsource (windows, linux)",
             "budget": {"rule_seconds": a.rule_seconds, "max_nodes": a.max_nodes, "max_states": a.max_states,
                        "pair_seconds": a.pair_seconds},
             "analyses": ", ".join(["check", "exclusions"] + ([] if a.no_overlap else ["overlap"])
                                   + ([] if a.no_certify else ["certificates"])),
             "not_covered": "correlation rules, timeframes, external filters and other constructs listed in "
                            "docs/concepts/limitations.md are reported as undetermined, never as passing"}
    report = REPORT.build(check_rows, exclusion_rows, overlap_result, scope=scope, certificates=certificates)
    if a.html:
        page = REPORT.render_html(report)     # render first: a failure must not truncate an old report
        with open(a.html, "w", encoding="utf-8") as stream:
            stream.write(page)
    if a.sarif:
        print(_dumps(_assure_sarif(report)))
    elif a.json:
        print(_dumps(report, indent=1, default=str))
    else:
        counts = report["counts"]
        print(f"[{a.semantic_profile}] {scope['rules']} rules: "
              + ", ".join(f"{REPORT.KINDS[k][0].lower()}: {n}" for k, n in sorted(counts.items())) if counts else
              f"[{a.semantic_profile}] {scope['rules']} rules: no findings")
        cov = report["certificate_coverage"]
        if cov["dead_rules"]:
            print(f"  dead rules with an independently verified certificate: {cov['certified']} of {cov['dead_rules']}")
        for f in report["findings"]:
            if f["kind"] != "refinement":
                print(f"  {f['kind']}: {_u(f.get('path'))}" + (f" ({_u(f['detail'])})" if f.get("detail") else ""))
        if a.html:
            print(f"  report written to {_u(a.html)}")
    if report["counts"].get("undetermined") and a.on_unknown == "fail":
        return 3
    blocking = ("dead-rule", "dead-identifier", "redundant-identifier", "exclusion-evasion", "duplicate", "redundant")
    return 1 if any(report["counts"].get(k) for k in blocking) and not a.no_fail else 0


_ASSURE_RULE_IDS = {"dead-rule": "RP001", "dead-identifier": "RP001", "exclusion-evasion": "RP002",
                    "undetermined": "RP004", "possible-evasion": "RP005", "duplicate": "RP007", "redundant": "RP007",
                    "refinement": "RP007", "subsumed": "RP007", "redundant-identifier": "RP008"}


def _assure_sarif(report):
    from . import report as REPORT
    results = []
    for f in report["findings"]:
        level = "note" if f["kind"] in ("refinement", "subsumed", "possible-evasion") else "warning"
        text = f"{REPORT.KINDS[f['kind']][0]} ({f['evidence']})" + (f": {f['detail']}" if f.get("detail") else "")
        location = ([{"physicalLocation": {"artifactLocation": {"uri": _uri(f["path"])}}}]
                    if f.get("path") and not str(f["path"]).startswith("(") else [])
        results.append({"ruleId": _ASSURE_RULE_IDS[f["kind"]], "level": level, "message": {"text": _sarif_text(text)},
                        "properties": {"kind": f["kind"], "evidence": f["evidence"]}, "locations": location})
    rules = [{"id": rid, "shortDescription": {"text": text}} for rid, text in (
        ("RP001", "Unsatisfiable rule or dead search identifier"),
        ("RP002", "Exclusion suppresses a hit with a catalogued low-capability event"),
        ("RP004", "Analysis undetermined"),
        ("RP005", "Exclusion reachable within the capability bound without a catalogued witness"),
        ("RP007", "Rule is subsumed by or duplicates another rule"),
        ("RP008", "Search identifier never changes whether the rule matches"))]
    return {"version": "2.1.0", "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
            "runs": [{"tool": {"driver": {"name": "ruleproof", "version": __version__, "rules": rules}},
                      "results": results, "properties": {"scope": report["scope"], "counts": report["counts"]}}]}


def cmd_certify(a):
    from . import certificate

    try:
        with wall_limit(a.rule_seconds):
            proof = certificate.certify(a.rules, a.claim, semantic_profile=a.semantic_profile)
            payload = certificate.serialize(proof)
        print(payload)
        return 0
    except (certificate.CertificateError, WallTimeout, RecursionError, OSError) as exc:
        # Unreadable input exits 3 like every other certificate refusal (docs/guides/certificates.md).
        print(f"ruleproof: {_u(exc)}", file=sys.stderr)
        return 3


def cmd_verify(a):
    from . import certificate

    try:
        with wall_limit(a.rule_seconds):
            proof = certificate.load_certificate(a.certificate)
            header = certificate.verify(proof, a.rules, semantic_profile=a.semantic_profile, claim=a.claim,
                                        max_seconds=a.rule_seconds)
        print(_dumps(dict(header, verified=True)))
        return 0
    except (certificate.CertificateError, WallTimeout, RecursionError, OSError) as exc:
        print(f"ruleproof: certificate rejected: {exc}", file=sys.stderr)
        return 3
    except MemoryError:
        print("ruleproof: certificate rejected: out of memory", file=sys.stderr)
        return 3


def build_parser():
    p = argparse.ArgumentParser(prog="ruleproof", description=__doc__.split("\n\n")[0])
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, sarif=True):
        sp.add_argument("--json", action="store_true")
        if sarif:
            sp.add_argument("--sarif", action="store_true")
        sp.add_argument("--no-fail", action="store_true", help="exit 0 even when findings exist")
        sp.add_argument("--max-nodes", type=int, default=200_000)
        sp.add_argument("--max-states", type=int, default=50_000)
        sp.add_argument("--rule-seconds", type=_positive_seconds, default=30.0)
        sp.add_argument("--semantic-profile", choices=PROFILES, default=SCALAR)
        return sp

    def isolation(sp):
        sp.add_argument("--jobs", type=_positive_integer, default=1,
                        help="analyse files in this many isolated worker processes")
        sp.add_argument("--memory-mib", type=_positive_integer,
                        help="address-space limit per worker (Linux); implies worker isolation")
        return sp

    s = isolation(common(sub.add_parser("check", help="find dead rules and dead or redundant search identifiers")))
    s.add_argument("rules", nargs="+"); s.set_defaults(f=cmd_check)
    s = isolation(common(sub.add_parser("exclusions", help="test whether exclusions let a low-capability attacker hide")))
    s.add_argument("rules", nargs="+")
    s.add_argument("--profile", help="threat profile name (windows, linux) or path"); s.set_defaults(f=cmd_exclusions)
    s = common(sub.add_parser("diff", help="compare two versions of a rule")); s.add_argument("old"); s.add_argument("new")
    s.add_argument("--logsource-contract", choices=("windows-sysmon",),
                   help="compare versions with different logsource declarations under a deployment "
                        "contract (pySigma sysmon and windows-logsources pipelines; needs the contracts extra)")
    s.set_defaults(f=cmd_diff)
    s = common(sub.add_parser("harden", help="single-candidate exclusion repair (superseded by repair)"), sarif=False); s.add_argument("rules", nargs="+")
    s.add_argument("--evidence", help="benign events (JSONL[.gz]) the exclusions were observed suppressing")
    s.add_argument("--max-events", type=_positive_integer, default=MAX_EVENTS,
                   help="refuse event files with more events than this (default %(default)s)")
    s.add_argument("--out", help="write accepted hardened rules here"); s.add_argument("--profile")
    s.add_argument("--show-patch", action="store_true", help="print the proposed YAML diff")
    s.set_defaults(f=cmd_harden)
    s = isolation(common(sub.add_parser("repair", help="review proven repair candidates against split benign telemetry"),
                         sarif=False))
    s.add_argument("rules", nargs="+")
    s.add_argument("--benign", help="benign events (JSONL[.gz]) of the rule's log source")
    s.add_argument("--max-events", type=_positive_integer, default=MAX_EVENTS,
                   help="refuse event files with more events than this (default %(default)s)")
    s.add_argument("--split", default="0.5,0.25,0.25", help="train,validation,test fractions in time order")
    s.add_argument("--time-field", default="UtcTime")
    s.add_argument("--max-alert-rate", type=float, help="abstain when the validation new-alert rate bound exceeds this")
    s.add_argument("--profile"); s.add_argument("--show-patch", action="store_true")
    s.add_argument("--accept", help="write this proven candidate (an analyst decision)")
    s.add_argument("--out", help="directory for an accepted candidate; existing files are never overwritten")
    s.set_defaults(f=cmd_repair, rule_seconds=120.0)
    s = common(sub.add_parser("replay", help="count alerts and suppressions on a JSON Lines event log"), sarif=False); s.add_argument("rules", nargs="+")
    s.add_argument("--events", required=True); s.set_defaults(f=cmd_replay)
    s = common(sub.add_parser("xcheck", help="execute pySigma SQLite queries and compare with the reference"), sarif=False); s.add_argument("rules", nargs="+")
    s.add_argument("--pipeline", help="pySigma pipeline containing unconditional field-name mappings")
    s.set_defaults(f=cmd_xcheck)
    review = common(sub.add_parser("review", help="check committed Sigma changes"))
    review.add_argument("--repo", default=".")
    review.add_argument("--base", required=True)
    review.add_argument("--head", default="HEAD")
    review.add_argument("--pathspec", action="append", help="Git pathspec for rule files or directories")
    review.add_argument("--on-unknown", choices=("fail", "report"), default="fail")
    review.add_argument("--memory-mib", type=_positive_integer)
    review.add_argument("--max-changes", type=_positive_integer, default=500)
    review.add_argument("--config", help="YAML review policy (a 'review' mapping); flags override it")
    review.add_argument("--exclusions", dest="exclusions", action="store_true", default=True,
                        help="run exclusion-regression analysis of changed rules (default; overrides a policy)")
    review.add_argument("--no-exclusions", dest="exclusions", action="store_false",
                        help="skip exclusion-regression analysis of changed rules")
    review.add_argument("--on-findings", choices=("fail", "report"),
                        help="exit 1 (fail, default) or 0 (report) on findings; overrides a policy")
    review.set_defaults(f=cmd_review, _parser=review, _command="review")
    s = common(sub.add_parser("overlap", help="find rules that duplicate or are subsumed by other rules"))
    s.add_argument("rules", nargs="+")
    s.add_argument("--pair-seconds", type=_positive_seconds, default=2.0,
                   help="solver budget for one rule pair (default %(default)s)")
    s.add_argument("--total-seconds", type=_positive_seconds, default=3600.0,
                   help="wall-clock limit for the whole analysis (default %(default)s)")
    s.add_argument("--certify", action="store_true",
                   help="export and independently verify a certificate for each finding")
    s.set_defaults(f=cmd_overlap)
    s = isolation(common(sub.add_parser("assure", help="run every rule-set analysis and write one assurance report")))
    s.add_argument("rules", nargs="+")
    s.add_argument("--profile", help="threat profile name (windows, linux) or path")
    s.add_argument("--html", help="write an offline HTML report to this path")
    s.add_argument("--on-unknown", choices=("fail", "report"), default="fail",
                   help="exit 3 (fail, default) or 0 (report) when an analysis is undetermined")
    s.add_argument("--no-overlap", action="store_true", help="skip duplicate and subsumption analysis")
    s.add_argument("--no-certify", action="store_true", help="skip certificate export and verification")
    s.add_argument("--pair-seconds", type=_positive_seconds, default=2.0)
    s.add_argument("--total-seconds", type=_positive_seconds, default=3600.0)
    s.set_defaults(f=cmd_assure)
    from .certificate import CLAIMS
    prove = sub.add_parser("certify", help="export a proof that a separate checker can verify")
    prove.add_argument("rules", nargs="+")
    prove.add_argument("--claim", choices=CLAIMS, default="unsat")
    prove.add_argument("--semantic-profile", choices=PROFILES, default=SCALAR)
    prove.add_argument("--rule-seconds", type=_positive_seconds, default=30.0)
    prove.set_defaults(f=cmd_certify)
    verify = sub.add_parser("verify", help="check an exported proof against its exact rule files")
    verify.add_argument("certificate")
    verify.add_argument("rules", nargs="+")
    verify.add_argument("--claim", choices=CLAIMS, required=True,
                        help="the claim you expect; a certificate for any other claim is rejected")
    verify.add_argument("--semantic-profile", choices=PROFILES, default=SCALAR)
    verify.add_argument("--rule-seconds", type=_positive_seconds, default=30.0)
    verify.set_defaults(f=cmd_verify)
    return p


def _positive_integer(raw):
    value = int(raw)
    if value < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return value


MAX_SECONDS = 1_000_000.0   # about 11.6 days; far below the platform timer limits


def _positive_seconds(raw):
    value = float(raw)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("expected a positive finite duration")
    if value > MAX_SECONDS:
        raise argparse.ArgumentTypeError(f"duration above the {MAX_SECONDS:.0f}-second maximum")
    return value


_UNSAFE = {c: f"\\x{c:02x}" for c in [*range(0x00, 0x09), 0x0b, 0x0c, 0x0d, *range(0x0e, 0x20), 0x7f,
                                       *range(0x80, 0xa0)]}
_UNSAFE.update({c: f"\\u{c:04x}" for c in [*range(0x202a, 0x202f), *range(0x2066, 0x206a), 0x200e, 0x200f]})


def _sarif_text(text):
    """SARIF viewers render message text; strip the same control and bidirectional characters."""
    return text.translate(_UNSAFE)


class _SafeText:
    """Escape terminal control and bidirectional-override characters from untrusted rule
    titles, paths and values. JSON and SARIF output already escapes them, so it is unchanged."""

    def __init__(self, stream):
        self._stream = stream

    def write(self, text):
        return self._stream.write(text.translate(_UNSAFE))

    def __getattr__(self, name):
        return getattr(self._stream, name)


def _utf8(stream):
    """Write UTF-8 when the stream would otherwise use a legacy code page.

    On Windows, output redirected to a file or pipe uses the ANSI code page (cp1252), which
    cannot encode many rule titles (Greek and Cyrillic homoglyph rules, for example), and the
    command failed with a UnicodeEncodeError. A Windows console already writes Unicode."""
    encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "").replace("_", "")
    if encoding in ("utf8", "utf8sig"):
        return
    try:
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError, OSError):
        pass


def main(argv=None):
    p = build_parser()
    argv = sys.argv[1:] if argv is None else list(argv)
    a = p.parse_args(argv)
    if getattr(a, "_parser", None) is not None:
        a._given = _given_options(a._parser, argv[argv.index(a._command) + 1:] if a._command in argv else argv)
    if not hasattr(a, "sarif"):
        a.sarif = False
    stdout, stderr = sys.stdout, sys.stderr
    for stream in (stdout, stderr):
        _utf8(stream)
    sys.stdout, sys.stderr = _SafeText(stdout), _SafeText(stderr)
    try:
        return a.f(a)
    except (OSError, ValueError) as e:
        print(f"ruleproof: {e}", file=sys.stderr)
        return 2
    except MemoryError:
        print("ruleproof: out of memory; the analysis is undetermined", file=sys.stderr)
        return 3
    except Exception as e:  # noqa: BLE001 - exit 1 means findings, so an internal failure must not use it
        if os.environ.get("RULEPROOF_DEBUG"):
            raise
        print(f"ruleproof: internal error ({type(e).__name__}: {e}); the analysis is undetermined. "
              "Set RULEPROOF_DEBUG=1 for a traceback.", file=sys.stderr)
        return 3
    finally:
        sys.stdout, sys.stderr = stdout, stderr


if __name__ == "__main__":
    raise SystemExit(main())
