"""Assurance report: one JSON document and an offline, self-contained HTML view of it.

The HTML has no external resources. Every value taken from rules, paths or events is escaped
with html.escape, because rule content is untrusted.
"""
from __future__ import annotations

from datetime import datetime, timezone
import html
import json

from . import __version__
from .text import json_safe, printable

SCHEMA = "ruleproof-assurance-report-v1"

# status -> (label, meaning) shown in the legend
EVIDENCE = {
    "PROVEN": "Holds for every event under the stated semantic profile (solver refutation).",
    "CERTIFIED": "PROVEN, and an exported certificate was accepted by the separate checker.",
    "WITNESSED": "An example event was constructed and replayed by the independent matcher.",
    "POSSIBLE": "Not refuted within the capability bound; no catalogued example exists.",
    "UNDETERMINED": "Not decided within the budget or outside the supported semantics. Never a pass.",
}

KINDS = {
    "dead-rule": ("Dead rule", "PROVEN", "The rule can never match any event."),
    "dead-identifier": ("Dead search identifier", "PROVEN", "A selection can never match, so part of the condition is inert."),
    "redundant-identifier": ("Redundant search identifier", "PROVEN", "Replacing a selection with true or false leaves the rule's matches unchanged, so it has no effect."),
    "exclusion-evasion": ("Exclusion evasion", "WITNESSED", "A catalogued low-capability event matches the detection but is suppressed by an exclusion."),
    "possible-evasion": ("Possible evasion", "POSSIBLE", "An exclusion is reachable within the capability bound without a catalogued example."),
    "duplicate": ("Semantic duplicate", "PROVEN", "Two rules match exactly the same events."),
    "redundant": ("Redundant rule", "PROVEN", "Every event the rule matches is also matched by a rule of equal or higher level."),
    "refinement": ("Refinement", "PROVEN", "The rule is a stricter version of a broader, lower-level rule."),
    "subsumed": ("Subsumed rule", "PROVEN", "Every event the rule matches is also matched by another rule; a level is missing."),
    "undetermined": ("Undetermined", "UNDETERMINED", "The analysis did not reach a decision."),
}


def build(check_rows, exclusion_rows, overlap_result, *, scope, certificates=None):
    """Combine analysis rows into the versioned report document."""
    findings = []
    certificates = certificates or {}
    for row in check_rows:
        status = (row.get("rule_satisfiable") or {}).get("status")
        base = {"path": row.get("path"), "rule": row.get("rule"), "id": row.get("id")}
        if row.get("error") or status == "UNKNOWN":
            findings.append(dict(base, kind="undetermined", analysis="check",
                                 detail=row.get("error") or "; ".join((row.get("rule_satisfiable") or {}).get("reasons", []))))
        elif status == "UNSAT":
            cert = certificates.get(row.get("path"))
            findings.append(dict(base, kind="dead-rule", analysis="check", certificate=cert,
                                 evidence="CERTIFIED" if cert and cert.get("verified") else "PROVEN"))
        for name, reasons in (row.get("undetermined_identifiers") or {}).items():
            findings.append(dict(base, kind="undetermined", analysis="check",
                                 detail=f"identifier {name}: " + "; ".join(map(str, reasons))))
        for name in row.get("unsatisfiable_identifiers") or []:
            findings.append(dict(base, kind="dead-identifier", analysis="check", detail=name, evidence="PROVEN"))
        if row.get("redundancy_incomplete"):
            findings.append(dict(base, kind="undetermined", analysis="check",
                                 detail="redundant-identifier analysis did not complete within its budget"))
        for name, how in (row.get("redundant_identifiers") or {}).items():
            findings.append(dict(base, kind="redundant-identifier", analysis="check", evidence="PROVEN",
                                 detail=f"{name} {how_text(how)}"))
    for row in exclusion_rows:
        verdict = str(row.get("verdict", ""))
        base = {"path": row.get("path"), "rule": row.get("rule"), "id": row.get("id")}
        if verdict == "UNDETERMINED" or row.get("error"):
            findings.append(dict(base, kind="undetermined", analysis="exclusions", detail=row.get("error") or verdict))
        elif verdict.startswith("EVADABLE") or verdict.startswith("POSSIBLY_EVADABLE"):
            branch = next((b for b in row.get("branches", []) if b.get("capability") or b.get("possible_level")
                           or b.get("witnessed_level")), {})
            witness = branch.get("evasion_witness") or branch.get("possible_witness")
            findings.append(dict(base, kind="exclusion-evasion" if verdict.startswith("EVADABLE") else "possible-evasion",
                                 analysis="exclusions", detail=f"{verdict} through {branch.get('branch')}",
                                 witness=witness, evidence="WITNESSED" if verdict.startswith("EVADABLE") else "POSSIBLE"))
    if overlap_result is not None:
        for f in overlap_result["findings"]:
            certs = f.get("certificate") or []
            findings.append({"path": f["rule"]["path"], "rule": f["rule"]["title"], "id": f["rule"]["id"],
                             "kind": f["kind"], "analysis": "overlap",
                             "detail": f"{f['meaning']}: {f['by']['path']} ({f['by']['title']})",
                             "evidence": "CERTIFIED" if certs and all(c["verified"] for c in certs) else "PROVEN",
                             "certificate": certs or None})
        skipped = (overlap_result.get("stats") or {}).get("skipped", {}).get("undetermined", 0)
        if skipped:
            findings.append({"path": "(rule set)", "kind": "undetermined", "analysis": "overlap",
                             "detail": f"{skipped} rules were left out of overlap because their own satisfiability "
                                       "was undetermined"})
        if (overlap_result.get("stats") or {}).get("undetermined") and not overlap_result.get("undetermined_pairs"):
            findings.append({"path": "(rule set)", "kind": "undetermined", "analysis": "overlap",
                             "detail": "overlap analysis did not complete"})
        for pair in overlap_result.get("undetermined_pairs", []):
            findings.append({"path": pair["rule"], "kind": "undetermined", "analysis": "overlap",
                             "detail": f"subsumption by {pair['by']}: {pair['reason']}"})
    for f in findings:
        f.setdefault("evidence", KINDS[f["kind"]][1])
    counts = {}
    for f in findings:
        counts[f["kind"]] = counts.get(f["kind"], 0) + 1
    dead = [f for f in findings if f["kind"] == "dead-rule"]
    return {
        "schema": SCHEMA, "ruleproof_version": __version__,
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scope": scope, "counts": counts,
        "certificate_coverage": {"dead_rules": len(dead),
                                 "certified": sum(1 for f in dead if f["evidence"] == "CERTIFIED")},
        "overlap_stats": overlap_result["stats"] if overlap_result is not None else None,
        "findings": findings,
    }


def how_text(how):
    from .analyses import REDUNDANCY
    return REDUNDANCY.get(how, how)


_CSS = """
:root{color-scheme:light;--bg:#f4f6f9;--panel:#fff;--ink:#0f1f35;--muted:#5a6b80;--faint:#8a98aa;--line:#dde3ea;
--soft:#f5f7fa;--accent:#0f766e;--accent-soft:#e3f3ef;--proven:#0f766e;--witnessed:#a15c07;--possible:#5b4b9a;
--undet:#b42318;--navy:#0f1f35}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:14.5px/1.55 Inter,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
header.top{background:#fff;border-bottom:1px solid var(--line)}
.bar{max-width:1180px;margin:0 auto;padding:18px 20px;display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.mark{width:40px;height:40px;border-radius:10px;background:var(--navy);position:relative;flex:none}
.mark:before{content:"";position:absolute;left:13px;top:10px;width:4px;height:20px;border-radius:2px;background:#fff}
.mark:after{content:"";position:absolute;left:13px;top:18px;width:16px;height:4px;border-radius:2px;background:#fff}
.mark i{position:absolute;right:7px;bottom:7px;width:7px;height:7px;border-radius:50%;background:#2dd4bf}
.brand{font-weight:750;font-size:19px;letter-spacing:-.02em}.brand span{color:var(--accent)}
.meta{margin-left:auto;color:var(--muted);font-size:13px;text-align:right}
main{max-width:1180px;margin:0 auto;padding:26px 20px 64px}
h1{font-size:26px;margin:0 0 4px;letter-spacing:-.02em}h2{font-size:15px;margin:34px 0 12px;text-transform:uppercase;
letter-spacing:.06em;color:var(--muted)}
.sub{color:var(--muted);margin:0 0 22px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));gap:12px}
.tile{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px;position:relative;overflow:hidden}
.tile:before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:var(--line)}
.tile.hit:before{background:var(--accent)}.tile.warn:before{background:var(--witnessed)}.tile.bad:before{background:var(--undet)}
.tile b{display:block;font-size:28px;font-weight:700;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.tile span{color:var(--muted);font-size:12.5px}.tile.zero b{color:var(--faint)}
.mix{display:flex;height:12px;border-radius:999px;overflow:hidden;background:var(--soft);margin:16px 0 8px}
.mix i{display:block;height:100%}
.mixkey{display:flex;flex-wrap:wrap;gap:14px;color:var(--muted);font-size:12.5px}
.mixkey b{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:6px;vertical-align:0}
.grid2{display:grid;grid-template-columns:1.2fr 1fr;gap:14px}@media (max-width:860px){.grid2{grid-template-columns:1fr}}
.box{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px 18px}
dl{display:grid;grid-template-columns:max-content 1fr;gap:6px 18px;margin:0}dt{color:var(--muted)}dd{margin:0}
.legend{display:grid;grid-template-columns:max-content 1fr;gap:8px 14px;margin:0;align-items:center}
.badge{display:inline-block;border-radius:999px;padding:1px 10px;font-size:11.5px;font-weight:650;letter-spacing:.03em;
border:1px solid currentColor;white-space:nowrap;background:#fff}
.PROVEN{color:var(--proven)}.CERTIFIED{color:#fff;background:var(--proven);border-color:var(--proven)}
.WITNESSED{color:var(--witnessed)}.POSSIBLE{color:var(--possible)}.UNDETERMINED{color:var(--undet)}
.controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:4px 0 14px}
input[type=search]{flex:1 1 260px;padding:9px 12px;border:1px solid var(--line);border-radius:10px;
background:#fff;color:var(--ink);font:inherit}input[type=search]:focus{outline:2px solid var(--accent-soft);border-color:var(--accent)}
button{font:inherit;font-size:12.5px;padding:6px 12px;border-radius:999px;border:1px solid var(--line);
background:#fff;color:var(--ink);cursor:pointer}button[aria-pressed=true]{background:var(--navy);color:#fff;border-color:var(--navy)}
.finding{background:var(--panel);border:1px solid var(--line);border-radius:12px;margin:0 0 8px}
.finding[open]{box-shadow:0 6px 18px rgba(15,31,53,.06)}
.finding summary{list-style:none;cursor:pointer;padding:12px 16px;display:grid;
grid-template-columns:180px 1fr max-content;gap:14px;align-items:baseline}
.finding summary::-webkit-details-marker{display:none}
.kind{font-weight:650;font-size:13px}.path{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px;
overflow-wrap:anywhere}.title{color:var(--muted);font-size:13px}
.body{padding:2px 16px 14px;border-top:1px solid var(--line)}
pre{background:var(--soft);border:1px solid var(--line);border-radius:10px;padding:12px;overflow:auto;font-size:12.5px}
.empty{color:var(--muted);padding:20px;text-align:center}
@media (max-width:640px){.finding summary{grid-template-columns:1fr}.meta{margin-left:0;text-align:left}}
footer{color:var(--muted);font-size:12.5px;margin-top:40px;border-top:1px solid var(--line);padding-top:16px}
"""

_JS = """
const q=document.getElementById('q'),items=[...document.querySelectorAll('.finding')],
chips=[...document.querySelectorAll('[data-kind-filter]')],none=document.getElementById('none');
let kind='all';function apply(){const t=q.value.toLowerCase();let n=0;for(const el of items){
const show=(kind==='all'||el.dataset.kind===kind)&&(!t||el.dataset.text.includes(t));el.hidden=!show;if(show)n++}
none.hidden=n>0}q.addEventListener('input',apply);for(const c of chips)c.addEventListener('click',()=>{
kind=c.dataset.kindFilter;for(const o of chips)o.setAttribute('aria-pressed',String(o===c));apply()});
"""


_CONTROL = {c: f"\\x{c:02x}" for c in [*range(0x00, 0x09), 0x0b, 0x0c, 0x0d, *range(0x0e, 0x20), 0x7f,
                                        *range(0x80, 0xa0)]}
_CONTROL.update({c: f"\\u{c:04x}" for c in [*range(0x202a, 0x202f), *range(0x2066, 0x206a), 0x200e, 0x200f]})


def _e(value):
    text = "" if value is None else printable(value)
    text = text.translate(_CONTROL)
    return html.escape(text, quote=True)


def render_html(report):
    scope = report["scope"]
    counts = report["counts"]
    tiles = [("Rules analysed", scope.get("rules", 0))]
    tiles += [(label, counts.get(k, 0)) for k, label in (
        ("dead-rule", "Dead rules"), ("dead-identifier", "Dead search identifiers"),
        ("redundant-identifier", "Redundant search identifiers"),
        ("exclusion-evasion", "Witnessed exclusion evasions"), ("possible-evasion", "Possible evasions"),
        ("duplicate", "Semantic duplicates"), ("redundant", "Redundant rules"),
        ("undetermined", "Undetermined analyses"))]
    cov = report["certificate_coverage"]
    tiles.append(("Dead rules certified", f"{cov['certified']} / {cov['dead_rules']}"))
    parts = [f"<!doctype html><html lang=en><head><meta charset=utf-8>"
             f"<meta name=viewport content='width=device-width,initial-scale=1'>"
             f"<meta http-equiv=Content-Security-Policy content=\"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'\">"
             f"<meta name=color-scheme content=light>"
             f"<title>RuleProof assurance report</title><style>{_CSS}</style></head><body>"
             f"<header class=top><div class=bar><div class=mark><i></i></div>"
             f"<div class=brand>Rule<span>Proof</span></div>"
             f"<div class=meta>RuleProof {_e(report['ruleproof_version'])} · schema {_e(report['schema'])}<br>"
             f"generated {_e(report['generated'])}</div></div></header><main>",
             "<h1>Assurance report</h1>",
             f"<p class=sub>{_e(format(scope.get('rules', 0), ','))} rules from {_e(', '.join(scope.get('inputs', [])))}</p>",
             "<section class=tiles aria-label='Summary'>"]
    tone = {"Rules analysed": "", "Undetermined analyses": "bad", "Witnessed exclusion evasions": "warn",
            "Possible evasions": "warn", "Dead rules certified": "hit"}
    for k, v in tiles:
        zero = v == 0
        cls = "tile" + (" zero" if zero else " " + tone.get(k, "hit") if tone.get(k, "hit") else "")
        shown = f"{v:,}" if isinstance(v, int) else v
        parts.append(f"<div class='{cls}'><b>{_e(shown)}</b><span>{_e(k)}</span></div>")
    evidence_counts = {}
    for f in report["findings"]:
        evidence_counts[f["evidence"]] = evidence_counts.get(f["evidence"], 0) + 1
    total = sum(evidence_counts.values())
    colours = {"CERTIFIED": "#0f766e", "PROVEN": "#5fb3a6", "WITNESSED": "#c8862a", "POSSIBLE": "#8b7cc8",
               "UNDETERMINED": "#d06a5f"}
    parts.append("</section>")
    if total:
        parts.append("<div class=mix role=img aria-label='Findings by evidence label'>")
        parts += [f"<i style='width:{100 * evidence_counts.get(k, 0) / total:.2f}%;background:{c}'></i>"
                  for k, c in colours.items() if evidence_counts.get(k)]
        parts.append("</div><div class=mixkey>")
        parts += [f"<span><b style='background:{c}'></b>{_e(k)} {evidence_counts[k]}</span>"
                  for k, c in colours.items() if evidence_counts.get(k)]
        parts.append("</div>")
    parts.append("<div class=grid2><div><h2>Assumptions and trust boundary</h2><div class=box><dl>")
    for key, label in (("semantic_profile", "Semantic profile"), ("threat_profile", "Threat profile"),
                       ("budget", "Budgets"), ("analyses", "Analyses run"), ("not_covered", "Not covered")):
        value = scope.get(key)
        if isinstance(value, dict):
            value = " · ".join(f"{k.replace('_', ' ')} {v:,}" if isinstance(v, int) else f"{k.replace('_', ' ')} {v}"
                               for k, v in value.items())
        if value is not None:
            parts.append(f"<dt>{_e(label)}</dt><dd>{_e(value)}</dd>")
    parts.append("</dl></div></div><div><h2>What the evidence labels mean</h2><div class=box><div class=legend>")
    parts += [f"<span><span class='badge {k}'>{k}</span></span><span>{_e(v)}</span>" for k, v in EVIDENCE.items()]
    parts.append("</div></div></div></div><h2>Findings</h2><div class=controls>"
                 "<input id=q type=search placeholder='Filter by path, title or detail' aria-label='Filter findings'>")
    parts.append("<button data-kind-filter=all aria-pressed=true>All</button>")
    for k in KINDS:
        if counts.get(k):
            parts.append(f"<button data-kind-filter={_e(k)} aria-pressed=false>{_e(KINDS[k][0])} ({counts[k]})</button>")
    parts.append("</div>")
    order = list(KINDS)
    for f in sorted(report["findings"], key=lambda f: (order.index(f["kind"]), str(f.get("path")))):
        label, _, meaning = KINDS[f["kind"]]
        text = " ".join(str(f.get(k) or "") for k in ("path", "rule", "detail", "kind")).lower()
        parts.append(f"<details class=finding data-kind={_e(f['kind'])} data-text=\"{_e(text)}\"><summary>"
                     f"<span class=kind>{_e(label)}</span><span><span class=path>{_e(f.get('path'))}</span><br>"
                     f"<span class=title>{_e(f.get('rule'))}</span></span>"
                     f"<span class='badge {_e(f['evidence'])}'>{_e(f['evidence'])}</span></summary><div class=body>"
                     f"<p>{_e(meaning)}</p>")
        if f.get("detail"):
            parts.append(f"<p><strong>Detail:</strong> {_e(f['detail'])}</p>")
        if f.get("witness") is not None:
            parts.append(f"<p><strong>Example event</strong> (replayed by the independent matcher):</p>"
                         f"<pre>{_e(json.dumps(json_safe(f['witness']), indent=2, default=str))}</pre>")
        if f.get("certificate"):
            parts.append(f"<p><strong>Certificate:</strong></p><pre>{_e(json.dumps(json_safe(f['certificate']), indent=2))}</pre>")
        parts.append(f"<p class=title>analysis: {_e(f.get('analysis'))} · id {_e(f.get('id'))}</p></div></details>")
    parts.append("<p id=none class=empty hidden>No findings match the filter.</p>")
    if not report["findings"]:
        parts.append("<p class=empty>No findings.</p>")
    parts.append("<footer>The absence of a finding is not a proof of safety unless the analysis completed: check the "
                 "undetermined analyses and the assumptions above. Example events are synthetic: they show what the "
                 "rule logic allows, not observed attacker behaviour.</footer>"
                 f"</main><script>{_JS}</script></body></html>")
    return "".join(parts)
