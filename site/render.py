"""Static fragments of the website, computed when the site is built.

Every verdict, example event, replay result and certificate shown on the home page comes from
running RuleProof on the example rules here, at build time; nothing is typed in by hand. The
playground then runs the same release wheel in the browser.
"""
from __future__ import annotations

import difflib
import html
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# build.py puts the unpacked release wheel first on sys.path, so these fragments are computed by
# the released engine itself; run on its own, this module uses the source tree.
if not os.environ.get("RULEPROOF_ENGINE_PATH"):
    sys.path.insert(0, str(ROOT / "src"))

from ruleproof import analyses, certificate, clear_caches, matcher  # noqa: E402
from ruleproof.sigma import compile_rule, load_yaml_docs  # noqa: E402

e = html.escape
BUDGET = 30.0

VERDICT_LINE = {
    "EQUIVALENT": "Both versions match exactly the same events. Refuted in both directions.",
    "BROADENED": "The new version matches every event the old one did, and more. Nothing was lost.",
    "NARROWED": "The new version matches only events the old one matched, and not all of them.",
    "CHANGED": "Each version matches events the other does not: detections lost and matches added.",
    "UNDETERMINED": "At least one direction was not decided. RuleProof reports why instead of guessing.",
}
CLAIM = {  # claim and rule order for the certificate of each verdict
    "EQUIVALENT": ("equivalent", ("old", "new"), "the two versions match the same events"),
    "BROADENED": ("subsumes", ("old", "new"), "every match of the old version is a match of the new one"),
    "NARROWED": ("subsumes", ("new", "old"), "every match of the new version is a match of the old one"),
}


def _rule(text, name):
    return compile_rule(load_yaml_docs(text)[0], name)


def _replay(text, event):
    return matcher.evaluate(load_yaml_docs(text)[0], event)


def _certify(texts, claim):
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for name, text in texts:
            path = os.path.join(tmp, name)
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            paths.append(path)
        cert = certificate.certify(paths, claim)
        header = certificate.verify(json.loads(certificate.serialize(cert)), paths, claim=claim)
        return header


def specimen(example):
    """Run the engine on one example edit, natively, and keep everything the page shows."""
    clear_caches()
    import time
    a, b = example["a"], example["b"]
    out = analyses.diff(_rule(a, "old.yml"), _rule(b, "new.yml"), {"deadline": time.monotonic() + BUDGET})
    spec = {"key": example["key"], "label": example["label"], "files": example.get("files", ["old.yml", "new.yml"]),
            "a": a, "b": b, "verdict": out["verdict"], "directions": {}}
    for key in ("lost_detections", "new_matches"):
        r = out[key]
        d = {"status": r["status"], "reasons": r.get("reasons", [])}
        if r.get("witness") is not None:
            d["witness"] = r["witness"]
            d["replay"] = {"old": _replay(a, r["witness"]), "new": _replay(b, r["witness"])}
        spec["directions"][key] = d
    if out.get("logsource_change"):
        spec["logsource_change"] = out["logsource_change"]
    if out["verdict"] in CLAIM:
        claim, order, meaning = CLAIM[out["verdict"]]
        texts = {"old": ("old.yml", a), "new": ("new.yml", b)}
        header = _certify([texts[k] for k in order], claim)
        spec["certificate"] = {"claim": claim, "order": [texts[k][0] for k in order], "meaning": meaning,
                               "schema": header["schema"], "sha256": header["rule_sha256"],
                               "unicode": header["unicode_version"], "verified": True}
    return spec


# --------------------------------------------------------------------------------------------
def yaml_lines(text, other, side):
    """Rule text as numbered lines; lines absent from the other version are marked."""
    mine, theirs = text.rstrip("\n").split("\n"), other.rstrip("\n").split("\n")
    sm = difflib.SequenceMatcher(a=mine if side == "old" else theirs, b=theirs if side == "old" else mine, autojunk=False)
    changed = set()
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag in ("replace", "delete") and side == "old":
            changed.update(range(i1, i2))
        if tag in ("replace", "insert") and side == "new":
            changed.update(range(j1, j2))
    cls = "del" if side == "old" else "add"
    out = []
    for i, line in enumerate(mine):
        m = re.match(r"^(\s*-?\s*)([^:'\"#]+?)(:)(.*)$", line)
        body = (e(m.group(1)) + '<span class="k">' + e(m.group(2)) + "</span>" + e(m.group(3)) + e(m.group(4))) if m else e(line)
        out.append(f'<span class="ln{" " + cls if i in changed else ""}">{body or " "}</span>')
    return "".join(out)


def relation_svg(verdict, title):
    """The two sets of matched events, drawn for the verdict. The same geometry as playground.js."""
    head = (f'<svg class="relation" viewBox="0 0 340 196" role="img" aria-label="{e(title)}">'
            '<rect class="space" x="1" y="1" width="338" height="194" rx="10"/>'
            '<text class="space-label" x="12" y="20">all events</text>')
    if verdict == "NARROWED":
        body = ('<ellipse class="set-old" cx="176" cy="108" rx="148" ry="76"/>'
                '<ellipse class="set-new" cx="216" cy="112" rx="86" ry="48"/>'
                '<text class="set-label" x="66" y="92">old</text>'
                '<text class="set-label new" x="216" y="96" text-anchor="middle">new</text>'
                '<text class="rel" x="216" y="122" text-anchor="middle">new ⊂ old</text>'
                '<circle class="pt-lost" cx="86" cy="120" r="7"/>'
                '<text class="pt-label" x="86" y="146" text-anchor="middle">lost event</text>')
    elif verdict == "BROADENED":
        body = ('<ellipse class="set-new" cx="176" cy="108" rx="148" ry="76"/>'
                '<ellipse class="set-old" cx="216" cy="112" rx="86" ry="48"/>'
                '<text class="set-label new" x="66" y="92">new</text>'
                '<text class="set-label" x="216" y="96" text-anchor="middle">old</text>'
                '<text class="rel" x="216" y="122" text-anchor="middle">old ⊂ new</text>'
                '<circle class="pt-gain" cx="86" cy="120" r="7"/>'
                '<text class="pt-label" x="86" y="146" text-anchor="middle">new match</text>')
    elif verdict == "EQUIVALENT":
        body = ('<ellipse class="set-old" cx="170" cy="108" rx="132" ry="70"/>'
                '<ellipse class="set-same" cx="170" cy="108" rx="132" ry="70"/>'
                '<text class="set-label" x="170" y="92" text-anchor="middle">old</text>'
                '<text class="rel" x="170" y="116" text-anchor="middle">old = new</text>'
                '<text class="set-label new" x="170" y="140" text-anchor="middle">new</text>')
    elif verdict == "CHANGED":
        body = ('<ellipse class="set-old" cx="128" cy="108" rx="104" ry="66"/>'
                '<ellipse class="set-new" cx="212" cy="108" rx="104" ry="66"/>'
                '<text class="set-label" x="74" y="66">old</text>'
                '<text class="set-label new" x="266" y="66" text-anchor="end">new</text>'
                '<circle class="pt-lost" cx="66" cy="112" r="7"/>'
                '<text class="pt-label" x="66" y="138" text-anchor="middle">lost</text>'
                '<circle class="pt-gain" cx="274" cy="112" r="7"/>'
                '<text class="pt-label" x="274" y="138" text-anchor="middle">gained</text>')
    elif verdict == "FIRES":
        body = ('<ellipse class="set-new" cx="170" cy="108" rx="120" ry="64"/><text class="set-label new" x="170" y="92" text-anchor="middle">rule</text>'
                '<circle class="pt-gain" cx="170" cy="118" r="7"/><text class="pt-label" x="170" y="144" text-anchor="middle">an event that fires it</text>')
    elif verdict == "NEVER":
        body = ('<text class="rel" x="170" y="104" text-anchor="middle">rule = ∅</text>'
                '<text class="pt-label" x="170" y="128" text-anchor="middle">no event satisfies the condition</text>')
    elif verdict == "EMPTY":
        body = ('<text class="rel" x="170" y="104" text-anchor="middle">pages = ∅</text>'
                '<text class="pt-label" x="170" y="128" text-anchor="middle">nothing matches this address</text>')
    else:
        body = ('<ellipse class="set-same" cx="128" cy="108" rx="104" ry="66"/>'
                '<ellipse class="set-same" cx="212" cy="108" rx="104" ry="66"/>'
                '<text class="rel" x="170" y="114" text-anchor="middle">not decided</text>')
    return head + body + "</svg>"


def kv(rows):
    return '<table class="kv"><tbody>' + "".join(
        f"<tr><td>{e(str(k))}</td><td>{v}</td></tr>" for k, v in rows) + "</tbody></table>"


def event_rows(event):
    return [(k, e(json.dumps(v, ensure_ascii=False))) for k, v in sorted(event.items())]


TICK = ('<svg class="tick {cls}" viewBox="0 0 16 16" aria-hidden="true">{path}</svg>')
YES = TICK.format(cls="tick-yes", path='<path d="M3 8.5l3 3 7-7" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>')
NO = TICK.format(cls="tick-no", path='<path d="M4 4l8 8M12 4l-8 8" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>')


def replay_line(replay):
    def one(name, value):
        word = {True: "matches", False: "does not match", None: "undecided"}[value]
        return f"<span>{YES if value else NO}{name} rule {word}</span>"
    return f'<p class="replay">{one("Old", replay["old"])}{one("New", replay["new"])}</p>'


def witness_block(spec):
    parts = []
    for key, title in (("lost_detections", "Lost detection, replayed by the separate matcher"),
                       ("new_matches", "New match, replayed by the separate matcher")):
        d = spec["directions"][key]
        if d.get("witness") is not None:
            parts.append(f'<div class="witness"><p class="witness-title">{title}</p>{kv(event_rows(d["witness"]))}{replay_line(d["replay"])}</div>')
    if not parts and spec["verdict"] == "EQUIVALENT":
        parts.append('<div class="witness"><p class="witness-title">No event separates the two versions</p>'
                     f'<p class="replay"><span>{YES}Refuted: lost detections</span><span>{YES}Refuted: new matches</span></p></div>')
    return "".join(parts)


def bench(specs, version):
    tabs, panels = [], []
    for i, s in enumerate(specs):
        sel = "true" if i == 0 else "false"
        tabs.append(f'<button class="bench-tab" type="button" role="tab" id="tab-{s["key"]}" aria-controls="spec-{s["key"]}" '
                    f'aria-selected="{sel}" tabindex="{0 if i == 0 else -1}" data-verdict="{s["verdict"]}">'
                    f'<span class="swatch sw-{s["verdict"]}" aria-hidden="true"></span>{e(s["label"])}</button>')
        cert = ""
        if s.get("certificate"):
            c = s["certificate"]
            cert = f'<span>Certificate for <code>{c["claim"]}</code> verified by the separate checker</span>'
        old_name, new_name = s["files"]
        panels.append(f'''<div class="spec" id="spec-{s["key"]}" role="tabpanel" aria-labelledby="tab-{s["key"]}" data-key="{s["key"]}">
<div class="spec-rules">
<figure class="rule-pane"><figcaption><b>{e(old_name)}</b><span>before</span></figcaption><pre class="yaml" data-side="old">{yaml_lines(s["a"], s["b"], "old")}</pre></figure>
<figure class="rule-pane"><figcaption><b>{e(new_name)}</b><span>after</span></figcaption><pre class="yaml" data-side="new">{yaml_lines(s["b"], s["a"], "new")}</pre></figure>
</div>
<div class="spec-result" aria-live="polite">
<p class="verdict v-{s["verdict"]}">{s["verdict"].capitalize()}</p>
<p class="verdict-line">{e(VERDICT_LINE[s["verdict"]])}</p>
{relation_svg(s["verdict"], "Events matched by the old and the new version: " + s["verdict"].lower())}
{witness_block(s)}
<div class="spec-foot">{cert}<a class="text-link" href="playground.html#{s["key"]}">Run this edit in the playground</a></div>
</div>
</div>''')
    return f'''<div class="bench" data-bench>
<div class="bench-bar"><div class="bench-tabs" role="tablist" aria-label="Example rule edits">{"".join(tabs)}</div>
<p class="bench-meta">Output of RuleProof {e(version)}, computed when this page was built</p></div>
{"".join(panels)}
<div class="bench-live" data-live hidden><p class="live-status" data-live-status>Edit either rule and the engine in your browser recomputes the result.</p>
<button class="btn btn-quiet btn-small" type="button" data-live-start>Edit these rules</button></div>
</div>'''


# --------------------------------------------------------------------------------------------
def blindspots():
    """Three views of one event space: what a linter, a replay test and RuleProof can see."""
    space = '<rect class="ev-space" x="1" y="1" width="318" height="178" rx="10"/>'
    old = '<ellipse class="{c}" cx="160" cy="92" rx="132" ry="70"/>'
    new = '<ellipse class="{c}" cx="196" cy="96" rx="78" ry="44"/>'
    old_small = '<ellipse class="{c}" cx="196" cy="114" rx="108" ry="54"/>'
    new_small = '<ellipse class="{c}" cx="224" cy="118" rx="62" ry="32"/>'
    lost = ('<path class="ev-lost" fill-rule="evenodd" d="M28 92a132 70 0 1 0 264 0a132 70 0 1 0 -264 0Z '
            'M118 96a78 44 0 1 0 156 0a78 44 0 1 0 -156 0Z"/>')
    samples = "".join(f'<circle class="ev-sample" cx="{x}" cy="{y}" r="4"/>' for x, y in
                      ((170, 86), (204, 78), (232, 104), (188, 116), (214, 96), (246, 84), (160, 104)))
    views = [
        ("A linter reads the text", "It checks syntax and conventions. Which events the rule matches is never computed.",
         f'{space}{old_small.format(c="ev-unseen")}{new_small.format(c="ev-unseen")}'
         '<text class="ev-text" x="16" y="28">Image|endswith: ✓</text><text class="ev-text" x="16" y="48">CommandLine|contains: ✓</text>',
         "pass", "Passes"),
        ("A replay test runs recorded events", "Every recorded event still matches. The lost events were never recorded.",
         f'{space}{old.format(c="ev-old")}{new.format(c="ev-new")}{samples}', "pass", "Passes"),
        ("RuleProof decides the sets", "It finds the region the edit dropped and replays an event from it.",
         f'{space}{old.format(c="ev-old")}{lost}{new.format(c="ev-new")}'
         '<circle class="ev-witness" cx="80" cy="90" r="7"/><text class="ev-text-strong" x="80" y="116" text-anchor="middle">\\pwsh.exe</text>',
         "found", "Narrowed, one event shown"),
    ]
    out = []
    for title, text, svg, cls, verdict in views:
        out.append(f'<figure class="view"><h3>{e(title)}</h3><svg viewBox="0 0 320 180" role="img" aria-label="{e(title)}">{svg}</svg>'
                   f'<p>{e(text)}</p><p class="view-verdict {cls}">{e(verdict)}</p></figure>')
    return '<div class="views">' + "".join(out) + "</div>"


def derivation(spec, scope):
    a = spec["a"]
    doc = load_yaml_docs(a)[0]
    det = doc["detection"]
    fields, mods = [], []
    for name, sel in det.items():
        if name == "condition" or not isinstance(sel, dict):
            continue
        for key in sel:
            f, *m = key.split("|")
            fields.append(f)
            mods.extend(m)
    lost, new = spec["directions"]["lost_detections"], spec["directions"]["new_matches"]
    word = {"SAT": "found an event", "UNSAT": "refuted, none exists", "UNKNOWN": "not decided"}
    c = spec["certificate"]
    lc = scope.get("logsource_change", {})
    steps = [
        ("Compile", "The rule becomes a formula over field predicates, with the modifiers resolved the way pySigma deploys them.",
         "rule_v1.yml, compiled",
         kv([("Condition", f'<span class="status-word">{e(str(det["condition"]))}</span>'),
             ("Fields", e(", ".join(sorted(set(fields))))),
             ("Modifiers", e(", ".join(sorted(set(mods)))))])),
        ("Decide", "Two questions settle any edit: what does the old rule match that the new one misses, and the reverse?",
         "Two subsumption queries",
         kv([("Old matches, new misses", f'<span class="status-word">{lost["status"]}</span>, {word[lost["status"]]}'),
             ("New matches, old missed", f'<span class="status-word">{new["status"]}</span>, {word[new["status"]]}'),
             ("Verdict", f'<span class="verdict-inline v-{spec["verdict"]}">{spec["verdict"].capitalize()}</span>')])),
        ("Replay", "The solver’s event is run through a matcher written separately from it. A rejected event never becomes an answer.",
         "Example event, replayed",
         kv(event_rows(lost["witness"])) + replay_line(lost["replay"])),
        ("Certify", "The refutation is exported as a certificate bound to the rule bytes, and checked without the solver.",
         "Certificate header",
         kv([("Claim", f'<code>{c["claim"]}</code>, {e(c["meaning"])}'),
             ("Rules", e(" then ".join(c["order"]))),
             ("SHA-256", "<br>".join(e(h[:24]) + "…" for h in c["sha256"])),
             ("Schema", e(c["schema"])),
             ("Checked", f'{YES} verified by the separate checker')])),
        ("Abstain", "Where the answer depends on something outside the model, RuleProof says so and gives the reason.",
         "The same rule with its log source changed",
         kv([("Verdict", f'<span class="verdict-inline v-{scope["verdict"]}">{scope["verdict"].capitalize()}</span>'),
             ("Reason", e("the log source changed from {} to {}; comparing them needs a field mapping".format(
                 (lc.get("before") or {}).get("category"), (lc.get("after") or {}).get("category")))),
             ("Logic alone", e(str(lc.get("detection_logic", "")).capitalize()))])),
    ]
    items = []
    for i, (title, text, name, body) in enumerate(steps):
        items.append(f'<li class="step"><div class="step-text"><div class="step-head"><span class="step-num" aria-hidden="true">{i + 1}</span><h3>{title}</h3></div><p>{e(text)}</p></div>'
                     f'<div class="artifact"><p class="artifact-name">{e(name)}</p>{body}</div></li>')
    return '<ol class="steps" data-steps>' + "".join(items) + "</ol>"


def ledger(data, equiv):
    c = data["checks"]
    oh = c["oracle_history"]["directions"]
    z3, ck, rs = c["z3"], c["checker2"], c["rsigma"]
    rows = [
        ("Z3", f"re-solved the refutations behind decided verdicts; {z3['not_encodable'] + z3['unknown']:,} were outside its encoding or unknown to it",
         z3["confirmed"], 0),
        ("Separately written oracle", f"its own parser and solvers, on {c['oracle_history']['pairs']:,} history edits in both directions",
         oh["rp=UNSAT oracle=UNSAT"] + oh["rp=SAT oracle=SAT"], c["oracle_history"]["clashes"]),
        ("Certificate checker", "re-derived every leaf of every exported certificate", c["certificates"]["verified"], 0),
        ("Second certificate checker", f"no shared code; {ck['accepted']:,} of {ck['sample']:,} accepted, the other {ck['sample'] - ck['accepted']} not confirmed, none refuted",
         ck["accepted"], 0),
        ("RSigma 0.28", f"an unrelated engine replaying RuleProof’s events; {rs['B_error']} RSigma errors", rs["A_rsigma_fires"] + rs["B_agree"], rs["B_disagree"]),
        ("Forged certificates", "tampered proofs; every one rejected by both checkers",
         ck["forged_reordered_rejected_by_both"] + c["forged_semantic"]["claim-equivalent / ruleproof"]["rejected"], 0),
        ("Browser engine", f"the playground’s WebAssembly build; {equiv['pairs'] - equiv['same_verdict']} edits undecided on one side within the budget",
         equiv["same_verdict"], equiv["contradictions"]),
    ]
    body = "".join(f'<tr><th scope="row">{e(n)}<span class="what">{e(w)}</span></th>'
                   f'<td class="num">{k:,}</td><td class="num zero">{z}</td></tr>' for n, w, k, z in rows)
    return ('<table class="ledger"><thead><tr><th scope="col">Check</th><th scope="col" class="num">Agreed</th>'
            f'<th scope="col" class="num">Contradicted</th></tr></thead><tbody>{body}</tbody></table>')


# ==================================================================================================
# The redesigned home page (design system: one section per screen, the product's own window).
# ==================================================================================================
def check_specimen(example):
    """Run `check` on one rule, natively, and keep what the page shows."""
    import time
    clear_caches()
    a = example["a"]
    out = analyses.check(_rule(a, "rule.yml"), {"deadline": time.monotonic() + BUDGET})
    r = out["rule_satisfiable"]
    spec = {"key": example["key"], "label": example["label"], "mode": "check", "files": example.get("files", ["rule.yml"]),
            "a": a, "status": r["status"], "reasons": r.get("reasons", []),
            "dead": out.get("unsatisfiable_identifiers", []), "redundant": out.get("redundant_identifiers", {})}
    if r.get("witness") is not None:
        spec["witness"] = r["witness"]
        spec["replay"] = _replay(a, r["witness"])
    if r["status"] == "UNSAT":
        header = _certify([("rule.yml", a)], "unsat")
        spec["certificate"] = {"claim": "unsat", "schema": header["schema"], "sha256": header["rule_sha256"], "verified": True}
    spec["verdict"] = {"SAT": "FIRES", "UNSAT": "NEVER", "UNKNOWN": "UNDETERMINED"}[r["status"]]
    return spec


CHECK_WORD = {"FIRES": "Can fire", "NEVER": "Never fires", "UNDETERMINED": "Undetermined"}
CHECK_CLASS = {"FIRES": "BROADENED", "NEVER": "NARROWED", "UNDETERMINED": "UNDETERMINED"}
CHECK_LINE = {"FIRES": "At least one event matches; the example was replayed by the separate matcher.",
              "NEVER": "Proved: no event satisfies the condition. The rule is dead.",
              "UNDETERMINED": "Not decided; the reason is reported."}
REDUNDANCY = {"both": "never affects whether the rule matches", "true": "is implied by the rest of the condition",
              "false": "is covered by the rest of the condition"}


def word_of(spec):
    return CHECK_WORD[spec["verdict"]] if spec.get("mode") == "check" else spec["verdict"].capitalize()


def cls_of(spec):
    return CHECK_CLASS[spec["verdict"]] if spec.get("mode") == "check" else spec["verdict"]


def relation_any(spec):
    v = spec["verdict"]
    if spec.get("mode") == "check":
        return relation_svg({"FIRES": "FIRES", "NEVER": "NEVER", "UNDETERMINED": "UNDETERMINED"}[v], CHECK_WORD[v])
    return relation_svg(v, "Events matched by the old and the new version: " + v.lower())


def chip(spec):
    return f'<span class="rp-chip rp-chip--{cls_of(spec)}">{e(word_of(spec))}</span>'


def yaml_single(text):
    out = []
    for line in text.rstrip("\n").split("\n"):
        m = re.match(r"^(\s*-?\s*)([^:'\"#]+?)(:)(.*)$", line)
        body = (e(m.group(1)) + '<span class="k">' + e(m.group(2)) + "</span>" + e(m.group(3)) + e(m.group(4))) if m else e(line)
        out.append(f'<span class="ln">{body or " "}</span>')
    return "".join(out)


def hero_window(spec, version):
    """The hero's picture: RuleProof's own window on the narrowed edit, with its verdict, the set
    relation and the lost event, all computed by the release wheel at build time."""
    old_name, new_name = spec["files"]
    lost = spec["directions"]["lost_detections"]
    return f'''<div class="hero__media rp-hero-media span-6 start-7">
  <div class="ui ui-panel ui-win rp-win" role="img" aria-label="RuleProof comparing {e(old_name)} with {e(new_name)}: narrowed, with the lost event">
    <div class="ui-win__bar"><span class="ui-dots" aria-hidden="true"><i></i><i></i><i></i></span><span class="ui-win__crumb">ruleproof diff <i>/</i> <b>{e(old_name)}</b> <i>to</i> <b>{e(new_name)}</b></span></div>
    <div class="rp-win__body">
      <pre class="yaml rp-yaml--tight">{yaml_lines(spec["a"], spec["b"], "old")}</pre>
      <pre class="yaml rp-yaml--tight">{yaml_lines(spec["b"], spec["a"], "new")}</pre>
      <div class="rp-win__result">
        <div class="rp-win__text">
          <span class="rp-verdict v-{spec["verdict"]}">{e(word_of(spec))}</span>
          <span class="rp-win__line">{e(VERDICT_LINE[spec["verdict"]])}</span>
          <div class="rp-win__event"><p class="witness-title">Lost event, replayed</p>{kv(event_rows(lost["witness"]))}{replay_line(lost["replay"])}</div>
        </div>
        <div class="rp-win__rel">{relation_any(spec)}</div>
      </div>
    </div>
  </div>
</div>'''


def reason_window(spec):
    """The FAQ's picture: RuleProof's window on the log-source edit, undetermined with its reason."""
    old_name, new_name = spec["files"]
    lc = spec.get("logsource_change") or {}
    before, after = (lc.get("before") or {}).get("category"), (lc.get("after") or {}).get("category")
    logic = str(lc.get("detection_logic", "")).lower()
    return f'''<div class="ui ui-panel ui-win rp-reason-win" role="img" aria-label="RuleProof comparing {e(old_name)} with {e(new_name)}: undetermined, because the log source changed">
  <div class="ui-win__bar"><span class="ui-dots" aria-hidden="true"><i></i><i></i><i></i></span><span class="ui-win__crumb">ruleproof diff <i>/</i> <b>{e(old_name)}</b> <i>to</i> <b>{e(new_name)}</b></span></div>
  <pre class="yaml rp-yaml--tight">{yaml_lines(spec["a"], spec["b"], "old")}</pre>
  <pre class="yaml rp-yaml--tight">{yaml_lines(spec["b"], spec["a"], "new")}</pre>
  <div class="rp-reason">
    <p class="rp-verdict v-UNDETERMINED">{e(word_of(spec))}</p>
    <table class="kv"><tbody><tr><td>Reason</td><td>log source changed</td></tr><tr><td>Before</td><td>{e(before)}</td></tr><tr><td>After</td><td>{e(after)}</td></tr><tr><td>Logic alone</td><td>{e(logic)}</td></tr><tr><td>Counted as a pass</td><td>never</td></tr></tbody></table>
  </div>
</div>'''


def open_pane(spec, first):
    hidden = "" if first else " hidden"
    if spec.get("mode") == "check":
        rules = f'<figure class="rule-pane"><figcaption><b>{e(spec["files"][0])}</b><span>rule</span></figcaption><pre class="yaml" data-side="old">{yaml_single(spec["a"])}</pre></figure>'
        detail = []
        if spec.get("witness") is not None:
            detail.append(f'<div class="witness"><p class="witness-title">An event that fires it</p>{kv(event_rows(spec["witness"]))}'
                          f'<p class="replay"><span>{YES}Replayed by the separate matcher</span></p></div>')
        finds = [f"<li><code>{e(n)}</code> can never match any event</li>" for n in spec["dead"]]
        finds += [f"<li><code>{e(n)}</code> {e(REDUNDANCY.get(h, h))}</li>" for n, h in spec["redundant"].items()]
        if finds:
            detail.append('<div class="witness"><p class="witness-title">Selections</p><ul class="rp-finds">' + "".join(finds) + "</ul></div>")
        cert = '<span>Certificate for <code>unsat</code> verified by the separate checker</span>' if spec.get("certificate") else ""
        line = CHECK_LINE[spec["verdict"]]
    else:
        old_name, new_name = spec["files"]
        rules = (f'<figure class="rule-pane"><figcaption><b>{e(old_name)}</b><span>before</span></figcaption><pre class="yaml" data-side="old">{yaml_lines(spec["a"], spec["b"], "old")}</pre></figure>'
                 f'<figure class="rule-pane"><figcaption><b>{e(new_name)}</b><span>after</span></figcaption><pre class="yaml" data-side="new">{yaml_lines(spec["b"], spec["a"], "new")}</pre></figure>')
        detail = [witness_block(spec)]
        if spec.get("logsource_change"):
            lc = spec["logsource_change"]
            detail.append(f'<div class="witness"><p class="witness-title">Log source changed</p><p class="rp-small">From {e((lc.get("before") or {}).get("category"))} to {e((lc.get("after") or {}).get("category"))}; comparing them needs a field mapping. The detection logic alone is {e(str(lc.get("detection_logic", "")).lower())}.</p></div>')
        c = spec.get("certificate")
        cert = f'<span>Certificate for <code>{c["claim"]}</code> verified by the separate checker</span>' if c else ""
        line = VERDICT_LINE[spec["verdict"]]
    return f'''<div class="rp-open" id="open-{spec["key"]}" data-key="{spec["key"]}" data-mode="{spec.get("mode", "diff")}"{hidden}>
  <div class="rp-open__rules">{rules}</div>
  <div class="rp-open__result">
    <p class="rp-verdict v-{cls_of(spec)}">{e(word_of(spec))}</p>
    <p class="rp-line">{e(line)}</p>
    {relation_any(spec)}
    {"".join(detail)}
    <div class="spec-foot">{cert}<a class="rp-more" href="playground.html#{spec["key"]}">Open in the playground</a></div>
  </div>
</div>'''


def app_frame(specs):
    rows = []
    for i, s in enumerate(specs):
        files = " and ".join(s["files"]) if s.get("mode") != "check" else s["files"][0]
        kind = "Check" if s.get("mode") == "check" else "Compare"
        rows.append(f'<li class="ui-win__row rp-row" data-row><button type="button" class="rp-row__btn" data-open="{s["key"]}" aria-controls="open-{s["key"]}" aria-pressed="{"true" if i == 0 else "false"}">'
                    f'<span class="ui-win__who">{e(s["label"])}</span><span class="ui-win__sub">{e(kind)}: {e(files)}</span>{chip(s)}</button></li>')
    return f'''<div class="ui app fill rp-app" role="group" aria-label="Nine example rules and edits, each analysed by RuleProof {e('')}">
  <div class="app__pane app__pane--list">
    <div class="ui ui-panel ui-win">
      <div class="ui-win__bar"><span class="ui-dots" aria-hidden="true"><i></i><i></i><i></i></span><span class="ui-win__crumb">RuleProof <i>/</i> <b>Examples</b></span></div>
      <div class="ui-win__main"><div class="ui-win__cols" aria-hidden="true"><span>Edit</span><span>Verdict</span></div>
        <ul class="ui-win__rows">{"".join(rows)}</ul></div>
    </div>
  </div>
  <div class="app__pane app__pane--open" data-bench>{"".join(open_pane(s, i == 0) for i, s in enumerate(specs))}
    <div class="bench-live" data-live hidden><p class="live-status" data-live-status>Edit the rules and the engine in your browser recomputes the verdict.</p>
      <button class="btn btn--secondary rp-btn-small" type="button" data-live-start>Edit these rules</button></div>
  </div>
</div>'''


def steps3(spec):
    lost, new = spec["directions"]["lost_detections"], spec["directions"]["new_matches"]
    word = {"SAT": "an event exists", "UNSAT": "refuted, none exists", "UNKNOWN": "not decided"}
    c = spec["certificate"]
    cards = [
        ("Decide the rule edit both ways", "Two queries settle any edit: what the old rule matches and the new one misses, and the reverse.",
         kv([("Old matches, new misses", f'<span class="status-word">{lost["status"]}</span> {word[lost["status"]]}'),
             ("New matches, old missed", f'<span class="status-word">{new["status"]}</span> {word[new["status"]]}'),
             ("Verdict", f'<span class="rp-verdict-inline v-{spec["verdict"]}">{spec["verdict"].capitalize()}</span>')])),
        ("Replay the event on both rules", "A matcher written separately from the solver runs the example on both rules.",
         kv(event_rows(lost["witness"])) + replay_line(lost["replay"])),
        ("Certify the rule refutation", "The proof is bound to the rule bytes and checked without the solver.",
         kv([("Claim", f'<code>{c["claim"]}</code>'), ("Rules", e(" then ".join(c["order"]))),
             ("SHA-256", "<br>".join(e(h[:20]) + "…" for h in c["sha256"])), ("Checked", f"{YES} verified")])),
    ]
    out = []
    for i, (t, p, body) in enumerate(cards):
        out.append(f'<article class="card card--row card--open span-4"><span class="step-num">{i + 1}</span><h3>{e(t)}</h3><p>{e(p)}</p>'
                   f'<div class="panel rp-panel"><div class="stage stage--fade-b"><div class="at-corner to-edge rp-at"><div class="ui ui-panel rp-term-card"><div class="rp-panel__body">{body}</div></div></div></div></div></article>')
    return "".join(out)


def cli_outputs(engine_dir):
    """Real command-line output for the feature cards, captured from the release wheel at build time."""
    import subprocess
    env = dict(os.environ, PYTHONPATH=str(engine_dir), COLUMNS="96", PYTHONIOENCODING="utf-8")
    runs = {
        "check": ["check", "examples/comparison/inert_alternatives.yml"],
        "overlap": ["overlap", "examples/overlap"],
        "exclusions": ["exclusions", "examples/rule_vss.yml"],
        "repair": ["repair", "examples/repair/raw_disk.yml", "--benign", "examples/repair/benign.jsonl"],
        "dead": ["check", "examples/comparison/dead_rule.yml"],
        "diff": ["diff", "examples/rule_v1.yml", "examples/rule_v2.yml"],
    }
    out = {}
    for key, args in runs.items():
        r = subprocess.run([sys.executable, "-m", "ruleproof", *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
        lines = [ln.rstrip() for ln in r.stdout.splitlines() if ln.strip()]
        out[key] = {"cmd": "ruleproof " + " ".join(a.split("/")[-1] if a.startswith("examples/") else a for a in args), "lines": lines, "code": r.returncode}
    return out


def terminal(out, max_lines=7):
    lines = out["lines"][:max_lines]
    body = "\n".join(e(l) for l in lines)
    return f'<pre class="rp-term"><span class="rp-term__cmd">$ {e(out["cmd"])}</span>\n{body}</pre>'


def panel_terminal(out, max_lines=7):
    """Real command output as a white terminal window on the card's lit panel, cut by its edge."""
    return ('<div class="stage stage--fade-b"><div class="at-corner to-edge rp-at">'
            f'<div class="ui ui-panel rp-term-card"><div class="rp-term-card__bar"><span class="ui-dots" aria-hidden="true"><i></i><i></i><i></i></span>Terminal</div>'
            f'{terminal(out, max_lines)}</div></div></div>')


def bento_rows(outs):
    small = [("Duplicate rule report", "Proven duplicates and rules contained in others.", "overlap"),
             ("Rule exclusions an attacker can enter", "The lowest privilege that can hide inside a filter.", "exclusions"),
             ("Rule filter repairs, proven", "A narrowed filter, checked against every event.", "repair"),
             ("Dead rule certificate", "A condition no event can satisfy, with a certificate.", "dead")]
    card = lambda t, p, k, n, w=4: (f'<article class="card card--row card--open span-{w}"><h3>{e(t)}</h3><p>{e(p)}</p>'
                               f'<div class="panel rp-panel">{panel_terminal(outs[k], n)}</div></article>')
    wide = (f'<article class="card card--row card--open span-6"><h3>Rule selections that never matter</h3>'
            f'<p>RuleProof checks each selection of a rule and proves which ones cannot change the result.</p>'
            f'<div class="panel rp-panel">{panel_terminal(outs["check"], 9)}</div></article>')
    return wide + card(*small[0], 8, 6), "".join(card(*x, 8) for x in small[1:])


def ledger_panel(data, equiv):
    return ('<div class="ui ui-panel ui-win rp-ledger-win"><div class="ui-win__bar"><span class="ui-dots" aria-hidden="true"><i></i><i></i><i></i></span>'
            '<span class="ui-win__crumb">validation-confirmatory.json <i>/</i> <b>checks</b></span></div>'
            f'<div class="rp-ledger-body">{ledger(data, equiv)}</div></div>')


def ci_panel(outs):
    wf = (ROOT / "integrations/examples/detection-repo-workflow.yml").read_text(encoding="utf-8")
    keep = [ln for ln in wf.splitlines() if ln.strip() and not ln.startswith("#")]
    return ('<div class="ui ui-panel ui-win rp-term-win"><div class="ui-win__bar"><span class="ui-dots" aria-hidden="true"><i></i><i></i><i></i></span>'
            '<span class="ui-win__crumb">.github/workflows/<b>ruleproof.yml</b></span></div>'
            f'<pre class="rp-term rp-term--light">{e(chr(10).join(keep[:12]))}</pre>'
            f'<div class="rp-term-sep">The annotation it writes on the pull request</div>{terminal(outs["diff"], 3)}</div>')


def counters(data, equiv):
    h, r = data["history"], data["rsac_holdout"]["ruleproof"]
    decided = sum(v for k, v in h["verdicts"].items() if k != "UNDETERMINED")
    items = [(f'{h["detection_edits"]:,}', "SigmaHQ edits that changed detection"),
             (f'{100 * decided / h["detection_edits"]:.1f}%', "of them decided over every event"),
             (f'{r["correct_definitive_strict"]:,} of {r["definitive"]:,}', "definitive answers right on unseen items"),
             (f'{equiv["same_verdict"]:,}', f'of {equiv["pairs"]:,} edits where the browser engine gave the native verdict')]
    return ('<div class="stats rp-stats" data-moment="counter-rolls">' +
            "".join(f'<div class="stat"><p class="t-stat" role="img" aria-label="{e(v)}">{e(v)}</p><p class="t-small muted">{e(t)}</p></div>' for v, t in items) + "</div>")



# ---- comparison with other tools -------------------------------------------------------------------
# Every figure below is read from a recorded experiment or copied from docs/competitive-analysis.md,
# never typed in for the page: E17 (docs/evidence/e17-sigma-blindspot.json), the conventional-checker
# experiment (docs/benchmarks.md, "Conventional checkers") and the confirmatory proxy tables
# (docs/assets/validation-confirmatory.json, "proxy").
DEFECTS = [("RuleProof", 5), ("pySigma 2.2.0 validators", 0), ("sigma-cli 4.1.0 + SigmaHQ validators", 0)]
CAPS = ["Lint", "Runtime matching", "Can it fire, over all events", "Semantic diff", "Subsumption", "Exclusion evasion", "Proven repair", "Certificates"]
CAP_ROWS = [  # from the capability matrix in docs/competitive-analysis.md (2026-12-01)
    ("RSigma 0.28.0", "YYNPPNPN"),
    ("pySigma 2.2.0", "YYNNPNNN"),
    ("SigmaHQ CI", "YYNNPNNN"),
    ("sigma-blindspot", "NPYNNNNN"),
    ("RuleScope 1.0.0", "PNNPPNNN"),
    ("SIGMASimTest", "NNNPPNNN"),
    ("RuleProof", "PPYYYYYY"),
]
CAP_WORD = {"Y": "yes", "P": "partly", "N": "no"}


def comparison_numbers(conf, e17):
    """The three measured comparisons, computed from the recorded tables."""
    total = sum(e17["crosstab"].values())
    rp = sum(v for k, v in e17["crosstab"].items() if k.endswith("| SAT") or k.endswith("| UNSAT"))
    sb = sum(v for k, v in e17["sigma_blindspot"]["summary"].items() if k in ("OK", "BLIND", "PARTIAL", "RULE_UNSAT"))
    both = sum(v for k, v in e17["crosstab"].items() if k.split(" | ")[0] in ("OK", "BLIND", "PARTIAL", "RULE_UNSAT") and k.split(" | ")[1] in ("SAT", "UNSAT"))
    t = conf["proxy"]["tables"]
    n = conf["proxy"]["decided"]

    def split(table, right, nocall, wrong_anyway=()):
        # right: the cheap signal's call matches the verified verdict; no direction: it makes no call
        # (a mixed tree change, an unclassified edit, a changed query, an error); wrong: everything else,
        # plus a changed query for an edit that changed nothing (a refactor reported as a change).
        r = sum(table.get(k, 0) for k in right)
        w = sum(v for k, v in table.items() if k not in right and (k.split(" | ")[0] not in nocall or k in wrong_anyway))
        return r, w, n - r - w
    rows = [
        ("Structural diff of the rule tree", split(t["structural"], {"broadened | BROADENED", "narrowed | NARROWED", "unchanged | EQUIVALENT"}, {"mixed"})),
        ("Exclusion-Ratchet classification", split(t["ratchet"], {"suppression | NARROWED", "relaxation | BROADENED"}, {"other"})),
        ("pySigma query text diff", split(t["pysigma"], {"no change | EQUIVALENT"}, {"changed", "error"}, {"changed | EQUIVALENT"})),
    ]
    for _, (a, b, c) in rows:
        assert a + b + c == n
    skipped = sum(v for k, v in e17["crosstab"].items() if k.startswith("SKIPPED |"))
    rp_unskipped = sum(v for k, v in e17["crosstab"].items() if not k.startswith("SKIPPED |") and k.split(" | ")[1] in ("SAT", "UNSAT"))
    return {"total": total, "ruleproof": rp, "blindspot": sb, "both": both, "edits": n, "direction": rows,
            "skipped": skipped, "rp_unskipped": rp_unskipped}


def _hbar(rows, width=360, unit="%", maxv=100.0, accent_first=True):
    """Horizontal bars: label above, bar, value at its end. rows: (label, value, text)."""
    h, out, y = 0, [], 0
    for i, (label, value, text) in enumerate(rows):
        w = max(2.0, (width - 118) * value / maxv)
        cls = "cmp-bar cmp-bar--rp" if (accent_first and i == 0) else "cmp-bar"
        out.append(f'<text class="cmp-label" x="0" y="{y + 13}">{e(label)}</text>'
                   f'<rect class="{cls}" x="0" y="{y + 20}" width="{w:.1f}" height="14" rx="3"/>'
                   f'<text class="cmp-val" x="{w + 8:.1f}" y="{y + 32}">{e(text)}</text>')
        y += 52
    return f'<svg class="cmp-svg" viewBox="0 0 {width} {y}" role="img" aria-label="{e("; ".join(f"{l}: {t}" for l, _, t in rows))}">{"".join(out)}</svg>'


def _stacked(rows, n, width=360):
    out, y = [], 0
    for label, (r, w, c) in rows:
        x = 0.0
        out.append(f'<text class="cmp-label" x="0" y="{y + 13}">{e(label)}</text>')
        for cls, v in (("cmp-right", r), ("cmp-wrong", w), ("cmp-none", c)):
            ww = width * v / n
            out.append(f'<rect class="{cls}" x="{x:.1f}" y="{y + 20}" width="{max(ww - 2, 0):.1f}" height="14" rx="2"/>')
            x += ww
        out.append(f'<text class="cmp-val" x="0" y="{y + 50}">{100 * r / n:.1f}% right, {100 * w / n:.1f}% wrong, {100 * c / n:.1f}% no direction</text>')
        y += 66
    aria = "; ".join(f"{l}: {100 * r / n:.1f}% right, {100 * w / n:.1f}% wrong, {100 * c / n:.1f}% no direction" for l, (r, w, c) in rows)
    return f'<svg class="cmp-svg" viewBox="0 0 {width} {y}" role="img" aria-label="{e(aria)}">{"".join(out)}</svg>'


def comparison_cards(c):
    pct = lambda a, b: 100 * a / b
    a = _hbar([("RuleProof", pct(c["ruleproof"], c["total"]), f'{pct(c["ruleproof"], c["total"]):.1f}%  ({c["ruleproof"]:,})'),
               ("sigma-blindspot", pct(c["blindspot"], c["total"]), f'{pct(c["blindspot"], c["total"]):.1f}%  ({c["blindspot"]:,})')])
    b = _hbar([(name, 100 * k / 5, f"{k} of 5") for name, k in DEFECTS])
    s = _stacked(c["direction"], c["edits"])
    card = lambda title, sub, svg, src: (f'<article class="card card--row cmp-card span-4"><h3>{e(title)}</h3><p class="cmp-sub">{sub}</p>'
                                         f'<div class="cmp-plot">{svg}</div><p class="cmp-src">{src}</p></article>')
    return "".join([
        card("Rules decided: can the rule fire?",
             f'{c["total"]:,} SigmaHQ rules, a Sysmon configuration that logs every event. sigma-blindspot skips {c["skipped"]:,} rules outside its scope; on the other {c["total"] - c["skipped"]:,}, it decided {100 * c["blindspot"] / (c["total"] - c["skipped"]):.1f}% and RuleProof {100 * c["rp_unskipped"] / (c["total"] - c["skipped"]):.1f}%. Both found no dead rule and agreed on all {c["both"]:,} rules both decided.',
             a, 'Experiment E17, <a href="https://github.com/DKtech-dev/THE-RULEPROOF-PLATFORM/blob/main/docs/evidence/e17-sigma-blindspot.json">recorded output</a>'),
        card("Planted semantic defects found",
             "Five rules with a defect in what they match: a dead rule, a swallowed selection, an evadable exclusion, an ambiguous scalar, inert selections.",
             b, '<a href="https://github.com/DKtech-dev/THE-RULEPROOF-PLATFORM/blob/main/docs/benchmarks.md#conventional-checkers">Conventional checkers</a>, same five files'),
        card("Direction of a rule edit",
             f'{c["edits"]:,} SigmaHQ history edits RuleProof decided, each with a replayed event or a refutation that no cross-check contradicted. Cheaper signals, scored against those verdicts:',
             s + '<p class="cmp-legend"><span><i class="cmp-right"></i>right</span><span><i class="cmp-wrong"></i>wrong</span><span><i class="cmp-none"></i>no direction</span></p>',
             'Confirmatory run, <a href="https://github.com/DKtech-dev/THE-RULEPROOF-PLATFORM/blob/main/docs/validation-confirmatory.md">proxy tables</a>'),
    ])


def capability_table():
    mark = {"Y": '<span class="cap cap--y">yes</span>', "P": '<span class="cap cap--p">partly</span>', "N": '<span class="cap cap--n">no</span>'}
    head = "".join(f'<th scope="col">{e(h)}</th>' for h in CAPS)
    body = "".join(('<tr class="cap-rp">' if name == "RuleProof" else "<tr>") + f'<th scope="row">{e(name)}</th>' + "".join(f"<td>{mark[x]}</td>" for x in row) + "</tr>"
                   for name, row in CAP_ROWS)
    return ('<div class="ui ui-panel ui-win cap-win"><div class="ui-win__bar"><span class="ui-dots" aria-hidden="true"><i></i><i></i><i></i></span>'
            '<span class="ui-win__crumb">competitive-analysis.md <i>/</i> <b>capabilities</b></span></div>'
            f'<div class="cap-scroll"><table class="cap-table"><thead><tr><th scope="col">Tool</th>{head}</tr></thead><tbody>{body}</tbody></table></div></div>')


def disclosure_chart(e19):
    """E19: what commit messages say about edits, by RuleProof's verdict (stacked bars)."""
    groups = [("lost", "Lost detections"), ("equivalent", "Changed nothing"), ("broadened", "Broadened only")]
    classes = [("discloses", "cmp-right", "names a reduction"), ("cosmetic", "cmp-wrong", "cosmetic or metadata only"),
               ("generic", "cmp-none", "generic")]
    width, y, out, aria = 640, 0, [], []
    for key, label in groups:
        c = e19["counts"][key]
        n = sum(c[k] for k, _, _ in classes)
        out.append(f'<text class="cmp-label" x="0" y="{y + 13}">{e(label)} ({n:,} edits)</text>')
        x = 0.0
        for k, cls, _ in classes:
            w = width * c[k] / n
            out.append(f'<rect class="{cls}" x="{x:.1f}" y="{y + 20}" width="{max(w - 2, 0):.1f}" height="16" rx="2"/>')
            x += w
        parts = ", ".join(f"{100 * c[k] / n:.1f}% {t}" for k, _, t in classes)
        out.append(f'<text class="cmp-val" x="0" y="{y + 54}">{e(parts)}</text>')
        aria.append(f"{label}: {parts}")
        y += 74
    svg = f'<svg class="cmp-svg" viewBox="0 0 {width} {y}" role="img" aria-label="{e("; ".join(aria))}">{"".join(out)}</svg>'
    legend = "".join(f'<span><i class="{cls}"></i>{e(t)}</span>' for _, cls, t in classes)
    return f'<div class="chart cmp-chart">{svg}<p class="cmp-legend">{legend}</p></div>'
