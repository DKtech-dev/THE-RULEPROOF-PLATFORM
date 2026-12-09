"""Render docs/assets/compare.svg: RuleProof against other Sigma tools, from recorded runs only.

Inputs, none typed here except the planted-defect counts, which are the result table of
experiments/exp_validator_comparison.py as recorded in docs/benchmarks.md ("Conventional checkers"):
  - docs/evidence/e17-sigma-blindspot.json   E17, both tools on the same 2,427 SigmaHQ rules
  - docs/assets/validation-confirmatory.json the confirmatory proxy tables (8,221 decided edits)

Usage: python scripts/render_comparison.py
"""
import json
import os

import figure_style as fs

from render_figures import ACCENT, ASSETS, BASE, INK, MUTED, PANEL, bar, svg
from render_figures import header, text

W = 960
DEFECTS = [("RuleProof", 5), ("pySigma 2.2.0 validators", 0), ("sigma-cli 4.1.0, SigmaHQ validators", 0)]
DECIDED = ("OK", "BLIND", "PARTIAL", "RULE_UNSAT")


def numbers(conf, e17):
    total = sum(e17["crosstab"].values())
    rp = sum(v for k, v in e17["crosstab"].items() if k.split(" | ")[1] in ("SAT", "UNSAT"))
    sb = sum(v for k, v in e17["sigma_blindspot"]["summary"].items() if k in DECIDED)
    t, n = conf["proxy"]["tables"], conf["proxy"]["decided"]

    def split(table, right, nocall, wrong_anyway=()):
        r = sum(table.get(k, 0) for k in right)
        w = sum(v for k, v in table.items() if k not in right and (k.split(" | ")[0] not in nocall or k in wrong_anyway))
        return r, w, n - r - w
    direction = [
        ("Structural diff", split(t["structural"], {"broadened | BROADENED", "narrowed | NARROWED", "unchanged | EQUIVALENT"}, {"mixed"})),
        ("Exclusion Ratchet", split(t["ratchet"], {"suppression | NARROWED", "relaxation | BROADENED"}, {"other"})),
        ("pySigma query diff", split(t["pysigma"], {"no change | EQUIVALENT"}, {"changed", "error"}, {"changed | EQUIVALENT"})),
    ]
    return total, rp, sb, n, direction


def figure(conf, e17):
    total, rp, sb, n, direction = numbers(conf, e17)
    head, top = header("RuleProof and other Sigma tools, measured on the same input",
                       "Recorded runs only: experiment E17, the conventional-checker experiment and the confirmatory proxy tables.")
    body = [head]
    col_w, gap, left = 280, 36, 28
    xs = [left + i * (col_w + gap) for i in range(3)]
    titles = [("Rules decided: can it fire?", f"{total:,} SigmaHQ rules"),
              ("Planted semantic defects found", "5 rule files, one defect each"),
              ("Direction of an edit", f"{n:,} decided SigmaHQ edits")]
    y0 = top + 8
    for x, (t, s) in zip(xs, titles):
        body.append(text(x, y0, t, 14, INK, weight=600))
        body.append(text(x, y0 + 19, s, 12, MUTED))
    y = y0 + 48
    track_w = col_w - 96

    def hbar(x, y, label, frac, value, accent):
        out = [text(x, y, label, 12.5, INK, weight=500), bar(x, y + 8, track_w, 14, PANEL, 3),
               bar(x, y + 8, max(track_w * frac, 2), 14, ACCENT if accent else BASE, 3),
               text(x + track_w + 10, y + 19, value, 12.5, INK, weight=600)]
        return "".join(out)

    body.append(hbar(xs[0], y, "RuleProof", rp / total, f"{100 * rp / total:.1f}%", True))
    body.append(hbar(xs[0], y + 46, "sigma-blindspot", sb / total, f"{100 * sb / total:.1f}%", False))
    skipped = sum(v for k, v in e17["crosstab"].items() if k.startswith("SKIPPED |"))
    rp_rest = sum(v for k, v in e17["crosstab"].items() if not k.startswith("SKIPPED |") and k.split(" | ")[1] in ("SAT", "UNSAT"))
    rest = total - skipped
    body.append(text(xs[0], y + 100, f"sigma-blindspot skips {skipped:,} rules outside its scope;", 12, MUTED))
    body.append(text(xs[0], y + 117, f"on the other {rest:,}: {100 * rp_rest / rest:.1f}% and {100 * sb / rest:.1f}%.", 12, MUTED))
    body.append(text(xs[0], y + 134, f"Both agreed on all {sb:,} rules both decided.", 12, MUTED))
    for i, (name, k) in enumerate(DEFECTS):
        body.append(hbar(xs[1], y + 46 * i, name, k / 5, f"{k} of 5", i == 0))
    right_c, wrong_c, none_c = fs.BROAD, fs.CHANGED, "#c5ced8"
    for i, (name, (r, w, c)) in enumerate(direction):
        yy = y + 60 * i
        body.append(text(xs[2], yy, name, 12.5, INK, weight=500))
        x = xs[2]
        for v, colour in ((r, right_c), (w, wrong_c), (c, none_c)):
            ww = col_w * v / n
            body.append(bar(x, yy + 8, max(ww - 1.5, 0), 14, colour, 2))
            x += ww
        body.append(text(xs[2], yy + 36, f"{100 * r / n:.1f}% right, {100 * w / n:.1f}% wrong", 11.5, MUTED))
    ly = y + 186
    lx = xs[2]
    for label, colour in (("right", right_c), ("wrong", wrong_c), ("no direction", none_c)):
        body.append(bar(lx, ly - 9, 10, 10, colour, 2))
        body.append(text(lx + 15, ly, label, 12, INK))
        lx += 70 if label != "no direction" else 0
    body.append(text(left, ly + 34, "Edit direction is scored against RuleProof's verdicts, each backed by a replayed event or a "
                                    "refutation and contradicted by none of the seven cross-checks.", 12, MUTED))
    return svg(W, ly + 58, "".join(body), "RuleProof compared with other Sigma tools on the same rules and edits")


def main():
    root = os.path.dirname(ASSETS)
    with open(os.path.join(ASSETS, "validation-confirmatory.json"), encoding="utf-8") as fh:
        conf = json.load(fh)
    with open(os.path.join(root, "evidence", "e17-sigma-blindspot.json"), encoding="utf-8") as fh:
        e17 = json.load(fh)
    fs.write(os.path.join(ASSETS, "compare.svg"), figure(conf, e17))
    print("wrote compare.svg")


if __name__ == "__main__":
    main()
