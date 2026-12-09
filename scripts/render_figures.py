"""Render the README and documentation charts from recorded results.

Inputs: docs/assets/benchmarks.json (earlier experiments) and docs/assets/validation-results.json
(computed by scripts/summarize_results.py from raw result files). Output: docs/assets/bench-*.svg.
Every chart is drawn on its own white card, so it reads the same on any page background.

Usage: python scripts/render_figures.py
"""
import html
import json
import math
import os

import figure_style as fs

ROOT = os.path.join(os.path.dirname(__file__), "..")
ASSETS = os.path.join(ROOT, "docs", "assets")

# The website's palette and type (scripts/figure_style.py); text is outlined when written.
INK, MUTED, FAINT = fs.INK, fs.MUTED, fs.FAINT
GRID, CARD_EDGE, PANEL = "#e8edf1", fs.RULE, fs.PAPER_2
BASE, ACCENT, ACCENT_SOFT = "#c5cfda", fs.ACCENT, fs.ACCENT_WASH
AMBER, RED, BLUE = fs.NARROW, fs.ERR, fs.EQ


def svg(width, height, body, label):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(label)}">'
            f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="14" fill="#ffffff" stroke="{CARD_EDGE}"/>'
            f"{body}</svg>\n")


def text(x, y, value, size=12.5, fill=INK, anchor="start", weight=400, family=fs.SANS):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{min(weight, 600)}" font-family="{family}">{html.escape(str(value))}</text>')


def header(title, subtitle, kicker=None):
    """Title in the display face and a one-line subtitle; the kicker argument is kept for callers
    but no longer drawn (no tracked-capital labels above headings)."""
    y = 40
    out = [text(28, y, title, 19, INK, weight=600, family=fs.SLAB), text(28, y + 22, subtitle, 12.5, MUTED)]
    return "".join(out), y + 46


def bar(x, y, w, h, fill, r=4):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" height="{h}" rx="{r}" fill="{fill}"/>'


def track(x, y, w, h):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h}" rx="4" fill="{PANEL}"/>'


def corpus(data, _):
    runs = data["corpus"]["runs"]
    w, left, row = 820, 250, 52
    head, top = header("Whole-corpus analysis time", data["corpus"]["label"], "Performance")
    h = top + len(runs) * row + 18
    full = w - left - 290
    peak = max(r["wall_s"] for r in runs)
    body = [head]
    for i, r in enumerate(runs):
        y = top + i * row
        fill = BASE if i == 0 else ACCENT
        body.append(text(28, y + 17, r["name"], 13, INK, weight=500))
        body.append(track(left, y, full, 24))
        body.append(bar(left, y, full * r["wall_s"] / peak, 24, fill))
        body.append(text(left + full + 14, y + 17, f'{r["wall_s"]:.0f} s', 13, INK, weight=600))
        body.append(text(left + full + 60, y + 17, f'{r["timeouts"]} timeouts · {r["peak_mb"]} MB peak', 12, MUTED))
    return svg(w, h, "".join(body), "Corpus analysis time per engine version")


def repair(data, _):
    groups = data["repair"]["groups"]
    w = 1000
    head, top = header("Benign alerts added by repairs",
                       "New alerts on held-out events of each host, and on another host (A \u2192 B). "
                       "Below each group: repairs deployed, automatic vs reviewed. Log scale.", "Operational cost")
    left, plot_h = 78, 190
    h = top + plot_h + 96
    group_w = (w - left - 40) / len(groups)
    top_value = 10 ** math.ceil(math.log10(max(g["legacy"] for g in groups)))
    y_of = lambda v: top + plot_h - (math.log10(v + 1) / math.log10(top_value + 1)) * plot_h
    body = [head]
    for tick in (0, 10, 100, 1000, 10000):
        if tick <= top_value:
            y = y_of(tick)
            body.append(f'<line x1="{left}" x2="{w - 40}" y1="{y:.1f}" y2="{y:.1f}" stroke="{GRID}"/>')
            body.append(text(left - 10, y + 4, f"{tick:,}", 11, FAINT, "end"))
    for i, g in enumerate(groups):
        x0 = left + i * group_w + group_w * 0.16
        bw = group_w * 0.3
        for j, (key, fill) in enumerate((("legacy", BASE), ("reviewed", ACCENT))):
            x = x0 + j * (bw + 5)
            y = y_of(g[key])
            body.append(bar(x, y, bw, round(top + plot_h - y, 1), fill, 3))
            body.append(text(x + bw / 2, y - 6, f'{g[key]:,}', 11, INK if j else MUTED, "middle", 600 if j else 400))
        body.append(text(x0 + bw + 2, top + plot_h + 20, g["name"], 11.5, INK, "middle", 500))
        body.append(text(x0 + bw + 2, top + plot_h + 35, f'{g["legacy_n"]} vs {g["reviewed_n"]}', 10.5, FAINT, "middle"))
    ly = h - 24
    body.append(bar(left, ly - 10, 12, 12, BASE, 3))
    body.append(text(left + 18, ly, "Automatic narrowing to observed values", 12, MUTED))
    body.append(bar(left + 300, ly - 10, 12, 12, ACCENT, 3))
    body.append(text(left + 318, ly, "RuleProof: proven candidates, recommended only when held-out data supports them", 12, MUTED))
    return svg(w, h, "".join(body), "Benign alerts added by repairs on held-out and cross-host telemetry")


def certificates(data, results):
    c = data["certificates"]
    stages = [("Literal proofs (rc0)", c["before_pct"], c["before"]), ("Wildcard proofs (rc1)", c["after_pct"], c["after"])]
    e14 = (results or {}).get("e14")
    if e14:
        inside = e14["fragment"]["v1"] + e14["fragment"]["v2"]
        stages.append(("+ windash and encodings (rc2)", e14["fragment"]["coverage_pct"], inside))
    w, left, row = 820, 250, 48
    head, top = header("Rules an independent checker can certify", f'Pinned SigmaHQ corpus, {c["rules"]:,} rules', "Proofs")
    h = top + len(stages) * row + 40
    full = w - left - 160
    body = [head]
    for i, (name, pct, n) in enumerate(stages):
        y = top + i * row
        body.append(text(28, y + 17, name, 13, INK, weight=500))
        body.append(track(left, y, full, 24))
        body.append(bar(left, y, full * pct / 100, 24, ACCENT if i == len(stages) - 1 else BASE))
        body.append(text(left + full + 14, y + 17, f"{pct}%", 13, INK, weight=600))
        body.append(text(left + full + 64, y + 17, f"{n:,}", 12, MUTED))
    if e14:
        note = (f'Median proof {e14["bytes"]["p50"]} bytes, generated in {1000 * e14["generate_s"]["p50"]:.0f} ms, '
                f'verified in {1000 * e14["verify_s"]["p50"]:.0f} ms')
    else:
        note = (f'Median proof {c["size_p50_b"]} bytes, generated in {c["generate_p50_ms"]} ms, '
                f'verified in {c["verify_p50_ms"]} ms')
    body.append(text(28, h - 20, note, 12, MUTED))
    return svg(w, h, "".join(body), "Certificate coverage of the corpus")


def backend(data, _):
    b = data["backend"]
    w, left, row = 820, 260, 56
    head, top = header("Executed backend queries vs. the reference matcher", b["label"], "Deployment")
    h = top + len(b["runs"]) * row + 6
    full = w - left - 190
    body = [head]
    for i, run in enumerate(b["runs"]):
        y = top + i * row
        share = run["rules"] / run["tested"]
        body.append(text(28, y + 16, run["name"], 13, INK, weight=500))
        body.append(track(left, y, full, 20))
        body.append(bar(left, y, max(full * share, 3), 20, AMBER if share > 0.05 else ACCENT))
        body.append(text(left + full + 14, y + 15, f'{run["rules"]:,} rules · {100 * share:.1f}%', 12.5, INK, weight=600))
        body.append(text(left, y + 37, run["cause"], 11.5, MUTED))
    return svg(w, h, "".join(body), "Rules whose executed backend query disagrees with the reference matcher")


def detection(data, _):
    det = data["detection"]
    w, left, row = 820, 250, 64
    head, top = header("Detection on public attack recordings", det["label"], "Attack replay")
    h = top + len(det["datasets"]) * row + 4
    full = w - left - 230
    body = [head]
    for i, ds in enumerate(det["datasets"]):
        y = top + i * row
        share = ds["detected"] / ds["recordings"]
        body.append(text(28, y + 16, ds["name"], 13, INK, weight=500))
        body.append(track(left, y, full, 20))
        body.append(bar(left, y, full * share, 20, ACCENT))
        body.append(text(left + full + 14, y + 15, f'{ds["detected"]} of {ds["recordings"]} · {100 * share:.0f}%', 12.5, INK, weight=600))
        body.append(text(left, y + 38, f'{ds["rules_fired"]} rules fired · proven repairs replayed on {ds["events_rechecked"]:,} '
                                       f'caught attack events: {ds["repair_missed"]} missed', 11.5, MUTED))
    return svg(w, h, "".join(body), "Share of attack recordings detected and repair preservation")


def history(_, results):
    e = (results or {}).get("e10")
    if not e:
        return None
    v = e["verdicts"]
    total = e["detection_changed"]
    parts = [("EQUIVALENT", "pure refactor", BLUE), ("BROADENED", "nothing lost", fs.BROAD),
             ("NARROWED", "detections lost", AMBER), ("CHANGED", "lost and gained", fs.CHANGED),
             ("UNDETERMINED", "outside the model", BASE)]
    w = 1000
    head, top = header(f"What {total:,} real rule edits did to detection coverage",
                       f"Every edit to a detection in SigmaHQ's history ({e['pairs']:,} rule-file revisions, "
                       f"{e['outcomes'].get('metadata-only', 0):,} of them metadata-only)", "SigmaHQ history")
    left, full = 28, w - 56
    h = top + 168
    body = [head]
    x = left
    for key, _, fill in parts:
        share = v.get(key, 0) / total
        body.append(bar(x, top, full * share, 30, fill, 0))
        x += full * share
    body.append(f'<rect x="{left}" y="{top}" width="{full}" height="30" rx="5" fill="none" stroke="#ffffff" stroke-width="2"/>')
    for i, (key, note, fill) in enumerate(parts):
        cx = left + i * (full / len(parts))
        body.append(bar(cx, top + 52, 10, 10, fill, 2))
        body.append(text(cx + 16, top + 62, key.capitalize(), 12.5, INK, weight=600))
        body.append(text(cx + 16, top + 82, f'{v.get(key, 0):,}', 20, INK, weight=650))
        body.append(text(cx + 16, top + 100, note, 11.5, MUTED))
    body.append(text(left, h - 22, 'Each lost or gained detection comes with a replayed example event. A diff of the converted '
                                   'query can say whether the query changed, not which events were lost or gained.', 12, MUTED))
    return svg(w, h, "".join(body), "Semantic verdicts for every detection edit in SigmaHQ history")


def main():
    data = json.load(open(os.path.join(ASSETS, "benchmarks.json")))
    results_path = os.path.join(ASSETS, "validation-results.json")
    results = json.load(open(results_path)) if os.path.exists(results_path) else None
    for name, render in (("bench-corpus.svg", corpus), ("bench-repair.svg", repair),
                         ("bench-certificates.svg", certificates), ("bench-backend.svg", backend),
                         ("bench-detection.svg", detection), ("bench-history.svg", history)):
        result = render(data, results)
        if result is None:
            continue
        fs.write(os.path.join(ASSETS, name), result)
        print("wrote", name)


if __name__ == "__main__":
    main()
