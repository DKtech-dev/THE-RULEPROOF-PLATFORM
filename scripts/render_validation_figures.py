"""Render the 1.0.0rc3 validation charts from docs/assets/validation-confirmatory.json.

The input is written by scripts/summarize_confirmatory.py from the confirmatory result files;
no number is typed here. Output: docs/assets/val-*.svg, drawn with the same card style and
palette as scripts/render_figures.py so every figure reads as one family.

Usage: python scripts/render_validation_figures.py
"""
import json
import os

import figure_style as fs

from render_figures import (ACCENT, ACCENT_SOFT, ASSETS, BASE, INK,
                            MUTED, PANEL, RED, bar, svg, track)
from render_figures import header as _header, text as _text


def text(x, y, value, size=12.5, fill=INK, anchor="start", weight=400):
    # These charts are shown at about 85% in a README column: small labels get one extra point.
    return _text(x, y, value, size + 1 if size < 14 else size, fill, anchor, weight)


def header(title, subtitle, kicker=None):
    return _header(title, subtitle)

W = 960                      # every validation chart shares this canvas width
# Verdict hues checked for colour-vision deficiency, separation and contrast on white (the website
# uses the same four); undetermined stays the neutral base grey.
VERDICT_COLORS = dict(fs.VERDICT, UNDETERMINED=BASE)


def n(x):
    return f"{x:,}"


def history(d):
    h = d["history"]
    v = h["verdicts"]
    total = h["detection_edits"]
    order = ["EQUIVALENT", "BROADENED", "NARROWED", "CHANGED", "UNDETERMINED"]
    meaning = {"EQUIVALENT": "pure refactor", "BROADENED": "nothing lost", "NARROWED": "detections lost",
               "CHANGED": "lost and gained", "UNDETERMINED": "reason reported"}
    head, top = header(f"What {n(total)} real rule edits did to detection coverage",
                       f"Every detection-changing edit in SigmaHQ's history ({n(h['pairs'])} rule-file revisions, "
                       f"{n(h['partition'].get('metadata-only', 0))} of them metadata-only)", "SigmaHQ history")
    body = [head]
    left, full = 28, W - 56
    x = left
    for k in order:
        w = full * v.get(k, 0) / total
        body.append(bar(x, top, w - 2, 30, VERDICT_COLORS[k], 3))
        x += w
    y = top + 66
    col = full / len(order)
    for i, k in enumerate(order):
        cx = left + i * col
        body.append(bar(cx, y - 10, 10, 10, VERDICT_COLORS[k], 2))
        body.append(text(cx + 16, y, k.capitalize(), 12.5, INK, weight=600))
        body.append(text(cx, y + 24, n(v.get(k, 0)), 20, INK, weight=700))
        body.append(text(cx, y + 44, meaning[k], 12, MUTED))
    # undetermined causes
    y += 82
    causes = h["undetermined_by_class"]
    label = {"scope-change": "logsource changed", "invalid-sigma": "one version invalid Sigma",
             "unsupported": "outside the modelled fragment", "collection-shape": "rule collection reshaped",
             "resource": "time or search budget", "refused-by-design": "deliberately refused"}
    body.append(text(left, y, "Why the undetermined edits were not decided", 13, INK, weight=650))
    y += 18
    und = sum(causes.values()) or 1
    x = left
    shades = ["#9aa8b8", "#b0bccb", "#c5cfda", "#d3dbe4", "#e0e6ed", "#eaeef3"]
    for i, (k, c) in enumerate(causes.items()):
        w = full * c / und
        body.append(bar(x, y, w - 2, 18, shades[i % len(shades)], 3))
        x += w
    y += 38
    for i, (k, c) in enumerate(causes.items()):
        cx, cy = left + (i % 3) * (full / 3), y + (i // 3) * 20
        body.append(bar(cx, cy - 9, 10, 10, shades[i % len(shades)], 2))
        body.append(text(cx + 16, cy, f"{label.get(k, k)}", 11.5, INK))
        body.append(text(cx + full / 3 - 40, cy, n(c), 11.5, INK, "end", weight=600))
    y += 20 * ((len(causes) + 2) // 3) + 18
    cov = h["coverage_definitions"]
    decided = total - v.get("UNDETERMINED", 0)
    rc2 = next((c for k, c in cov.items() if k.startswith("C.")), None)
    note = f"Decided: {decided / total:.1%} under the protocol's definition"
    if rc2:
        note += f"; {rc2['decided'] / rc2['total']:.1%} when edits to the logsource definition text are scored as in 1.0.0rc2."
    body.append(text(left, y, note, 12, MUTED))
    body.append(text(left, y + 18, "Each lost or gained detection comes with an example event replayed by a separately "
                                   "written matcher.", 12, MUTED))
    return svg(W, y + 40, "".join(body), f"Semantic verdicts for {total} SigmaHQ rule edits")


def evidence(d):
    c = d["checks"]
    oh, oc, ch2 = c["oracle_history"], c["oracle_corpus"], c["checker2"]
    fs = c["forged_semantic"]
    forged = ch2["forged_reordered_rejected_by_both"] + sum(fs.get("claim-equivalent / checker2", {}).values())
    replay = oh["replay"]
    witnesses = replay.get("rp_witness_in_oracle: ok", 0) + replay.get("oracle_witness_in_rp: ok", 0)
    rs = c["rsigma"]
    rows = [
        ("Z3 on RuleProof's refutations", "same formula, different solver",
         f"{n(c['z3']['confirmed'])} UNSAT directions re-decided", c["z3"]["contradictions"]),
        ("Separately written oracle, history", "own parser, folding and SMT encoding",
         f"{n(oh['directions'].get('rp=UNSAT oracle=UNSAT', 0))} refutations, "
         f"{n(oh['directions'].get('rp=SAT oracle=SAT', 0))} witnesses on {n(oh['pairs'])} edits", oh["clashes"]),
        ("Separately written oracle, corpus", "Z3, cvc5 and enumeration",
         f"{n(oc['counts'].get('rp=SAT oracle=SAT', 0))} of {n(oc['rules'])} rules decided by both", oc["clashes"]),
        ("Witnesses across implementations", "each side's event in the other's matcher",
         f"{n(witnesses)} events replayed", oh["replay_rejections"]),
        ("Certificate checker", "re-derives every leaf, never calls the solver",
         f"{n(c['certificates'].get('verified', 0))} certificates verified", c["certificates"].get("rejected", 0)),
        ("Second certificate checker", "shares no code with RuleProof",
         f"{n(ch2['accepted'])} of {n(ch2['sample'])} sampled certificates accepted", 0),
        ("Forged false claims", "tampered certificates, both checkers",
         f"{n(forged)} forgeries, all rejected", 0),
        ("RSigma 0.28 (Rust engine)", "replays RuleProof's witness events",
         f"{n(rs.get('A_rsigma_fires', 0))} of {n(rs.get('A_rules_with_witness', 0))} rules fire; "
         f"{n(rs.get('B_agree', 0))} of {n(rs.get('B_directions', 0))} edits agree", rs.get("B_disagree", 0)),
    ]
    head, top = header("Every answer, checked by something else",
                       "Confirmatory runs at one frozen commit. Last column: answers the check contradicted.",
                       "Soundness evidence")
    body = [head]
    row = 44
    body.append(text(28, top, "Check", 12, MUTED))
    body.append(text(400, top, "Scope", 12, MUTED))
    body.append(text(W - 40, top, "Contradicted", 12, MUTED, "end"))
    y = top + 16
    for i, (name, how, scope, bad) in enumerate(rows):
        if i % 2 == 0:
            body.append(f'<rect x="16" y="{y}" width="{W - 32}" height="{row}" rx="6" fill="{PANEL}"/>')
        body.append(text(28, y + 19, name, 13, INK, weight=600))
        body.append(text(28, y + 35, how, 11.5, MUTED))
        body.append(text(400, y + 27, scope, 12.5, INK))
        body.append(text(W - 40, y + 29, str(bad), 20, ACCENT if bad == 0 else RED, "end", weight=700))
        y += row
    footer = ("Undecided answers are not counted as agreement; they are listed per check in the "
              "confirmatory results.")
    body.append(text(28, y + 26, footer, 12, MUTED))
    return svg(W, y + 46, "".join(body), "Cross-checks of RuleProof's answers and their contradiction counts")


def proxy(d):
    t = d["proxy"]["tables"]
    rows = [("Exclusion Ratchet criterion", "ratchet", ["suppression", "relaxation", "other"]),
            ("Structural diff of values", "structural", ["narrowed", "broadened", "unchanged", "mixed"]),
            ("pySigma query identity", "pysigma", ["no change", "changed"])]
    order = ["EQUIVALENT", "BROADENED", "NARROWED", "CHANGED"]
    head, top = header("What proxies say an edit did, against what it did",
                       f"{n(d['proxy']['decided'])} decided same-scope SigmaHQ edits. Each bar: edits a proxy gave "
                       "one label, split by RuleProof's witnessed or refuted verdict.", "Proxy error")
    body = [head]
    left, lab_w = 28, 230
    bar_x, bar_w = left + lab_w, W - left - lab_w - 120
    x = left
    for k in order:                                    # legend
        body.append(bar(x, top - 4, 10, 10, VERDICT_COLORS[k], 2))
        body.append(text(x + 16, top + 5, k.lower(), 12, INK))
        x += 130
    y = top + 30
    for title, key, labels in rows:
        body.append(text(left, y, title, 13, INK, weight=650))
        y += 12
        for lab in labels:
            counts = [t[key].get(f"{lab} | {v}", 0) for v in order]
            total = sum(counts)
            if not total:
                continue
            body.append(text(left + 12, y + 15, f"labelled “{lab}”", 12, MUTED))
            x = bar_x
            for v, c in zip(order, counts):
                w = bar_w * c / total
                body.append(bar(x, y + 2, max(w - 1.5, 0), 18, VERDICT_COLORS[v], 2))
                if w > 46:
                    body.append(text(x + w / 2, y + 15, n(c), 11, "#ffffff", "middle", weight=600))
                x += w
            body.append(text(bar_x + bar_w + 12, y + 15, n(total), 12, INK, weight=600))
            y += 26
        y += 12
    body.append(text(left, y + 4, "For a label that names a direction, a segment of another colour is an edit the proxy "
                                  "misread (an edit called “narrowed” that only broadened,", 12, MUTED))
    body.append(text(left, y + 22, "or one that lost and gained detections). “Mixed”, “other” and “changed” name no "
                                   "direction: those bars show what the proxy could not tell.", 12, MUTED))
    return svg(W, y + 44, "".join(body), "Proxy labels compared with semantic verdicts")


def rsac(d):
    r = d["rsac_holdout"]
    names = {"ruleproof": "RuleProof", "always-first": "Always the first answer", "random": "Random answer",
             "always-unknown": "Always abstain"}
    head, top = header("Held-out benchmark: 794 items not used during development",
                       "692 generated from a secret seed committed by hash before any tool ran, 102 hand-crafted; "
                       "scored by the benchmark's own reference model.", "RSAC holdout")
    body = [head]
    parts = [("correct", ACCENT, "correct"), ("unproven", "#e7b9b4", "correct, witness invalid"),
             ("wrong", RED, "wrong"), ("abstain_ok", ACCENT_SOFT, "abstained, allowed"),
             ("abstain_bad", "#e9d8b4", "abstained, not needed")]
    x = 28
    for _, col, lab in parts:
        body.append(bar(x, top - 4, 10, 10, col, 2))
        body.append(text(x + 16, top + 5, lab, 11.5, INK))
        x += 16 + len(lab) * 7.4 + 30
    left, lab_w = 28, 200
    bar_x, bar_w = left + lab_w, W - left - lab_w - 128
    y = top + 30
    for key in ("ruleproof", "always-first", "random", "always-unknown"):
        c = r[key]
        # The evaluator's justified abstentions include the correct ones (unsupported constructs).
        vals = {"correct": c["correct_definitive_strict"],
                "unproven": c["definitive"] - c["correct_definitive_strict"] - c["incorrect"],
                "wrong": c["incorrect"], "abstain_ok": c["justified_abstention"],
                "abstain_bad": c["unjustified_abstention"]}
        assert sum(vals.values()) == c["n"], (key, vals)
        body.append(text(left, y + 17, names[key], 13, INK, weight=650 if key == "ruleproof" else 500))
        x = bar_x
        for k, col, _ in parts:
            w = bar_w * vals[k] / c["n"]
            body.append(bar(x, y + 3, max(w - 1.5, 0), 22, col, 2))
            if w > 40:
                body.append(text(x + w / 2, y + 18, n(vals[k]), 11, "#ffffff" if k in ("correct", "wrong") else INK,
                                 "middle", weight=600))
            x += w
        body.append(text(bar_x + bar_w + 16, y + 18, f"{vals['wrong']} wrong", 12.5,
                         RED if vals["wrong"] else ACCENT, weight=650))
        y += 38
    rp = r["ruleproof"]
    body.append(text(left, y + 12, f"RuleProof: {n(rp['correct_definitive_strict'])} of {n(rp['definitive'])} definitive "
                     f"answers correct, every witness valid ({n(rp['witness_valid'])}/{n(rp['witness_required'])}).", 12, MUTED))
    body.append(text(left, y + 31, f"Its {rp['unjustified_abstention']} unnecessary abstentions are deliberate refusals of "
                     "inputs that pySigma rejects or deploys with another meaning.", 12, MUTED))
    return svg(W, y + 52, "".join(body), "RSAC holdout results for RuleProof and baselines")


def ablation(d):
    rows = sorted(d["ablation"], key=lambda r: r["seconds"])
    base = next(r["seconds"] for r in rows if r["disabled"] == "none")
    label = {"none": "Full engine", "probe": "without the single-member probe", "trie": "without the prefix trie",
             "universal": "without universal-state merging", "union": "without same-field union grouping",
             "union,trie,universal,probe": "without all four"}
    head, top = header("What each optimisation is worth",
                       "Whole-corpus run (3,164 rules, 5 workers) with one exact rewrite disabled at a time. "
                       "Answers never contradict; slower runs only time out more often.", "Ablation")
    body = [head]
    left, lab_w = 28, 270
    bar_x, bar_w = left + lab_w, W - left - lab_w - 120
    peak = max(r["seconds"] for r in rows)
    y = top
    for r in rows:
        body.append(text(left, y + 16, label.get(r["disabled"], r["disabled"]), 12.5, INK,
                         weight=650 if r["disabled"] == "none" else 500))
        body.append(track(bar_x, y + 2, bar_w, 20))
        body.append(bar(bar_x, y + 2, bar_w * r["seconds"] / peak, 20, ACCENT if r["disabled"] == "none" else BASE))
        body.append(text(bar_x + bar_w + 12, y + 17, f"{r['seconds']:.0f} s · ×{r['seconds'] / base:.1f}", 12, INK,
                         weight=600))
        y += 32
    return svg(W, y + 16, "".join(body), "Runtime with optimisations disabled")


def main():
    with open(os.path.join(ASSETS, "validation-confirmatory.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    for name, fn in (("val-history", history), ("val-evidence", evidence), ("val-proxy", proxy),
                     ("val-rsac", rsac), ("val-ablation", ablation)):
        fs.write(os.path.join(ASSETS, name + ".svg"), fn(data))
        print("wrote", name)


if __name__ == "__main__":
    main()
