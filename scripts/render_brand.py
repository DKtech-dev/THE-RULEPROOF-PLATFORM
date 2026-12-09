"""Render the README banner, the social preview and the method diagrams in the website's style.

Usage: python scripts/render_brand.py
Writes docs/assets/banner.svg, social-preview.svg, architecture.svg, verification.svg and
review-flow.svg. Figures in verification.svg are read from docs/assets/validation-confirmatory.json.
The social preview PNG is a screenshot of social-preview.svg at 1280x640:
    node site/tests/social_png.mjs docs/assets/social-preview.svg docs/assets/social-preview.png  (needs playwright-core)
"""
from __future__ import annotations

import json
import os

import figure_style as fs
from figure_style import text, svg

ASSETS = os.path.join(fs.ROOT, "docs", "assets")


def mark(x, y, size):
    s = size / 68
    return (f'<g transform="translate({x} {y}) scale({s:.4f})"><rect width="68" height="68" rx="15" fill="{fs.INK}"/>'
            f'<path d="M24 17 V51 M24 34 H49" stroke="{fs.PAPER}" stroke-width="6" stroke-linecap="round" fill="none"/>'
            f'<circle cx="50" cy="50" r="5.4" fill="{fs.GLOW}"/></g>')


def relation_card(x, y, w, h, scale=1.0, witness=True):
    """The narrowing edit as two sets of events, with the lost event that proves it."""
    k = scale
    cx, cy = x + w * 0.5, y + h * 0.52
    body = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{12 * k:.1f}" fill="{fs.RAISED}" stroke="{fs.RULE_STRONG}"/>',
            text(x + 18 * k, y + 30 * k, "all events", 13 * k, fs.MUTED),
            f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{w * 0.43:.1f}" ry="{h * 0.33:.1f}" fill="{fs.SET_OLD}" stroke="{fs.INK_2}" stroke-width="{1.6 * k:.2f}"/>',
            f'<ellipse cx="{cx + w * 0.12:.1f}" cy="{cy + 4 * k:.1f}" rx="{w * 0.24:.1f}" ry="{h * 0.2:.1f}" fill="{fs.SET_NEW}" stroke="{fs.ACCENT}" stroke-width="{1.6 * k:.2f}"/>',
            text(x + w * 0.16, cy - 18 * k, "old", 15 * k, fs.INK_2, weight=600),
            text(cx + w * 0.12, cy - 10 * k, "new", 15 * k, fs.ACCENT_INK, "middle", 600),
            text(cx + w * 0.12, cy + 16 * k, "new ⊂ old", 18 * k, fs.INK, "middle", family=fs.MONO)]
    if witness:
        px, py = x + w * 0.2, cy + 12 * k
        body += [f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{8 * k:.1f}" fill="{fs.NARROW}" stroke="{fs.RAISED}" stroke-width="{2.5 * k:.1f}"/>',
                 text(px, py + 30 * k, "lost event", 13 * k, fs.INK_2, "middle"),
                 text(x + 18 * k, y + h - 22 * k, 'Image "\\pwsh.exe", CommandLine " -enc "', 13 * k, fs.INK_2, family=fs.MONO)]
    return "".join(body)


def swatches(x, y, size=14, gap=26):
    out, cx = [], x
    for name, colour in (("Equivalent", fs.EQ), ("Broadened", fs.BROAD), ("Narrowed", fs.NARROW),
                         ("Changed", fs.CHANGED), ("Undetermined", fs.UND)):
        out.append(f'<rect x="{cx}" y="{y - size * 0.72:.1f}" width="{size * 0.72:.1f}" height="{size * 0.72:.1f}" rx="2" fill="{colour}"/>')
        out.append(text(cx + size * 1.05, y, name, size, fs.INK_2))
        cx += size * 1.05 + fs.measure(name, size) + gap
    return "".join(out)


def banner():
    w, h = 1280, 400
    body = [mark(72, 60, 50), text(136, 96, "RuleProof", 34, fs.INK, weight=600, family=fs.SLAB, spacing=-0.6),
            text(72, 190, "What did this rule", 56, fs.INK, weight=600, family=fs.SLAB, spacing=-1.4),
            text(72, 250, "edit change?", 56, fs.INK, weight=600, family=fs.SLAB, spacing=-1.4),
            text(72, 298, "Sigma rules compared over every event they could match,", 20, fs.INK_2),
            text(72, 326, "answered with a replayed event or a checked certificate.", 20, fs.INK_2),
            swatches(72, 370, 14),
            relation_card(760, 52, 452, 300)]
    return svg(w, h, "".join(body), "RuleProof: what did this rule edit change? A narrowing edit drawn as two sets of events, "
               "with the lost event that proves it", radius=20)


def social(version):
    w, h = 1280, 640
    body = [mark(80, 72, 60), text(156, 116, "RuleProof", 40, fs.INK, weight=600, family=fs.SLAB, spacing=-0.8),
            text(80, 268, "What did this", 70, fs.INK, weight=600, family=fs.SLAB, spacing=-2),
            text(80, 346, "rule edit change?", 70, fs.INK, weight=600, family=fs.SLAB, spacing=-2),
            text(80, 412, "Sigma rules compared over every event they could match,", 24, fs.INK_2),
            text(80, 446, "with a replayed event or a checked certificate.", 24, fs.INK_2),
            swatches(80, 530, 17, 30),
            text(80, 588, f"dktech-dev.github.io/THE-RULEPROOF-PLATFORM        Release {version}        MIT licence", 18, fs.MUTED),
            relation_card(800, 150, 400, 330, 0.95)]
    return svg(w, h, "".join(body), "RuleProof: what did this rule edit change?", radius=0, border=False)


# ---- diagrams -------------------------------------------------------------------------------
STYLE = {"decide": (fs.RAISED, fs.INK, fs.INK), "check": (fs.ACCENT_WASH, fs.ACCENT, fs.ACCENT_INK),
         "io": (fs.PAPER_2, fs.RULE_STRONG, fs.INK)}


def box(x, y, w, h, title, lines=(), kind="decide"):
    fill, stroke, ink = STYLE[kind]
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{fill}" stroke="{stroke}" stroke-width="1.4"/>']
    n = len(lines)
    top = y + h / 2 - (n * 16) / 2 + 3
    out.append(text(x + w / 2, top, title, 14.5, ink, "middle", 600))
    for i, line in enumerate(lines):
        out.append(text(x + w / 2, top + 19 + i * 16, line, 12.5, fs.MUTED, "middle"))
    return "".join(out)


def arrow(points, colour=fs.FAINT, width=1.5):
    d = "M" + " L".join(f"{x} {y}" for x, y in points)
    (x1, y1), (x2, y2) = points[-2], points[-1]
    import math
    a = math.atan2(y2 - y1, x2 - x1)
    l, s = 9, 4.5
    p1 = (x2 - l * math.cos(a) + s * math.sin(a), y2 - l * math.sin(a) - s * math.cos(a))
    p2 = (x2 - l * math.cos(a) - s * math.sin(a), y2 - l * math.sin(a) + s * math.cos(a))
    return (f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{width}"/>'
            f'<path d="M{x2} {y2} L{p1[0]:.1f} {p1[1]:.1f} L{p2[0]:.1f} {p2[1]:.1f}Z" fill="{colour}"/>')


def head(title, sub, width):
    return text(32, 48, title, 21, fs.INK, weight=600, family=fs.SLAB, spacing=-0.3) + text(32, 74, sub, 13.5, fs.MUTED)


def architecture():
    w, h = 1000, 470
    b = [head("How an answer is produced, and who checks it", "Navy parts decide. Teal parts are written separately and check every answer before it is reported.", w),
         box(32, 128, 168, 60, "Sigma rules", ["files, collections, Git"], "io"),
         box(240, 128, 168, 60, "Compiler", ["reference semantics"]),
         box(448, 128, 190, 60, "Decision engine", ["Boolean search, automata"]),
         box(712, 104, 256, 56, "Independent matcher", ["replays every example event"], "check"),
         box(712, 182, 256, 56, "Certificate checker", ["own automata, bound to rule bytes"], "check"),
         box(240, 286, 168, 52, "Threat profile", ["catalogue, capability bound"], "io"),
         box(240, 352, 168, 52, "Benign telemetry", ["train, validate, test"], "io"),
         box(448, 300, 190, 88, "Analyses", ["check, diff, overlap", "exclusions, repair"]),
         box(712, 318, 256, 56, "Results", ["text, JSON, SARIF, report, proofs"], "io"),
         arrow([(200, 158), (238, 158)]), arrow([(408, 158), (446, 158)]),
         text(427, 120, "formula", 11.5, fs.MUTED, "middle"),
         arrow([(638, 150), (676, 150), (676, 132), (710, 132)], fs.ACCENT), text(668, 124, "SAT", 11.5, fs.ACCENT_INK, "end"),
         arrow([(638, 168), (676, 168), (676, 210), (710, 210)], fs.ACCENT), text(668, 226, "UNSAT", 11.5, fs.ACCENT_INK, "end"),
         arrow([(543, 188), (543, 298)]),
         arrow([(408, 312), (446, 326)]), arrow([(408, 378), (446, 362)]),
         arrow([(638, 346), (710, 346)]),
         arrow([(840, 238), (840, 316)], fs.ACCENT), text(852, 282, "only checked answers", 11.5, fs.ACCENT_INK),
         text(32, 446, "Anything outside the modelled semantics is reported as undetermined with its reason. A budget can turn an answer into undetermined, never into a verdict.", 12.5, fs.MUTED)]
    return svg(w, h, "".join(b), "RuleProof architecture: the compiler and decision engine produce answers; an independent "
               "matcher replays every event and a certificate checker re-derives every proof before results are reported")


def verification(data):
    c = data["checks"]
    oh = c["oracle_history"]
    r = data["rsac_holdout"]["ruleproof"]
    forged = c["checker2"]["forged_reordered_rejected_by_both"] + c["forged_semantic"]["claim-equivalent / ruleproof"]["rejected"]
    w, h = 960, 560
    b = [head("From a question to an answer you can check", "Top: what every run does. Bottom: what the 1.0.0rc3 validation checked in addition.", w),
         text(32, 116, "Every run", 14, fs.INK, weight=600),
         box(32, 140, 150, 60, "Question", ["is A and not B satisfiable?"]),
         box(222, 140, 170, 60, "Decision engine", ["search, automata product"]),
         box(440, 112, 170, 52, "Example event", ["a concrete flat event"]),
         box(650, 112, 170, 52, "Replay matcher", ["written separately"], "check"),
         box(440, 184, 170, 52, "Refutation", ["optionally a certificate"]),
         box(650, 184, 170, 52, "Certificate checker", ["re-derives, no solver"], "check"),
         text(846, 143, "Witnessed", 14, fs.T_BROAD, weight=600), text(846, 215, "Proved", 14, fs.T_BROAD, weight=600),
         arrow([(182, 170), (220, 170)]),
         arrow([(392, 160), (418, 160), (418, 138), (438, 138)], fs.ACCENT), text(410, 124, "SAT", 11.5, fs.ACCENT_INK, "end"),
         arrow([(392, 180), (418, 180), (418, 210), (438, 210)], fs.ACCENT), text(410, 230, "UNSAT", 11.5, fs.ACCENT_INK, "end"),
         arrow([(610, 138), (648, 138)]), arrow([(610, 210), (648, 210)]),
         arrow([(820, 138), (840, 138)], fs.ACCENT), arrow([(820, 210), (840, 210)], fs.ACCENT),
         arrow([(307, 200), (307, 268), (438, 268)]),
         text(450, 273, "Over budget or unsupported: undetermined, with its reason. Never counted as a pass.", 12.5, fs.MUTED),
         f'<line x1="32" y1="310" x2="928" y2="310" stroke="{fs.RULE}"/>',
         text(32, 344, "Validation of 1.0.0rc3, confirmatory runs at one frozen commit", 14, fs.INK, weight=600)]
    cards = [("Separately written oracle", "own parser, folding, Z3 and cvc5", f"0 clashes on {oh['pairs']:,} edits"),
             ("Second certificate checker", "no code shared with RuleProof", f"{forged:,} forgeries rejected"),
             ("Z3 on the same formulas", "every refutation behind a verdict", f"0 of {c['z3']['confirmed']:,} contradicted"),
             ("RSigma, a Rust engine", "fires on RuleProof's events", f"{c['rsigma']['A_rsigma_fires']:,} of {c['rsigma']['A_rules_with_witness']:,} corpus rules")]
    for i, (t, s, n) in enumerate(cards):
        x = 32 + i * 228
        b += [f'<rect x="{x}" y="364" width="212" height="92" rx="10" fill="{fs.RAISED}" stroke="{fs.RULE}"/>',
              text(x + 16, 392, t, 13.5, fs.INK, weight=600), text(x + 16, 411, s, 12, fs.MUTED),
              text(x + 16, 440, n, 14, fs.ACCENT_INK, weight=600)]
    b += [text(32, 490, f"Held-out benchmark: {r['n']} items scored by the benchmark's own reference model. {r['definitive']} definitive answers, "
                        f"{r['incorrect']} wrong, abstention on every unsupported construct.", 12.5, fs.INK_2),
          text(32, 530, "Every number is read from docs/assets/validation-confirmatory.json, generated from the recorded runs.", 12, fs.MUTED)]
    return svg(w, h, "".join(b), "How RuleProof answers are produced and checked, and what the confirmatory validation checked")


def review_flow():
    w, h = 1000, 250
    b = [head("Pull-request review", "Each changed rule is compared with its base version in an isolated worker.", w),
         box(32, 110, 180, 64, "Changed rules", ["base and head commits"], "io"),
         box(262, 110, 200, 64, "Isolated worker", ["one per file, time and memory caps"]),
         box(512, 98, 220, 88, "Semantic comparison", ["lost detections, new matches", "dead and redundant logic", "new low-capability evasions"]),
         box(782, 98, 186, 88, "SARIF and gate", ["annotations with", "example events", "exit 0, 1 or 3"], "check"),
         arrow([(212, 142), (260, 142)]), arrow([(462, 142), (510, 142)]), arrow([(732, 142), (780, 142)], fs.ACCENT),
         text(32, 224, "Exit 1 is a finding with evidence. Exit 3 means an analysis did not finish. Neither passes silently.", 12.5, fs.MUTED)]
    return svg(w, h, "".join(b), "Pull-request review: changed rules, an isolated worker per file, the semantic comparison, "
               "and SARIF annotations with a CI gate")


def main():
    with open(os.path.join(fs.ROOT, "src", "ruleproof", "__init__.py")) as fh:
        version = fh.read().split('__version__ = "')[1].split('"')[0]
    data = json.load(open(os.path.join(ASSETS, "validation-confirmatory.json")))
    for name, source in (("banner.svg", banner()), ("social-preview.svg", social(version)), ("architecture.svg", architecture()),
                         ("verification.svg", verification(data)), ("review-flow.svg", review_flow())):
        fs.write(os.path.join(ASSETS, name), source)
        print("wrote", name)


if __name__ == "__main__":
    main()
