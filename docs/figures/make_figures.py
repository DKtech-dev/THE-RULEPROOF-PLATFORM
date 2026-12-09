#!/usr/bin/env python3
"""Generate the manuscript's figures from figure_data.json (run verify_figure_data.py first).

Writes <name>.pdf (vector, for LaTeX) and <name>.png (300 dpi, for the Markdown draft) into
this directory. Palette: the validated reference categorical palette, light mode, in fixed
slot order (slot 1 ROBUST, 2 EVADABLE, 3 UNDETERMINED, 4 TIMEOUT, 5 ERROR)."""
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SLOT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
INK, INK2, GRID, SURF = "#191919", "#666666", "#e6e6e6", "#ffffff"
VERDICT_COLOR = dict(zip(["ROBUST", "EVADABLE", "UNDETERMINED", "TIMEOUT", "ERROR"], SLOT[:5]))

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 8.5, "axes.edgecolor": INK2, "axes.labelcolor": INK,
    "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": False, "pdf.fonttype": 42, "svg.fonttype": "none", "figure.dpi": 100,
    "legend.frameon": False, "axes.titlesize": 9, "axes.titleweight": "bold",
    "axes.titlelocation": "left"})


def load():
    with open(os.path.join(HERE, "figure_data.json"), encoding="utf-8") as fh:
        return json.load(fh)


def save(fig, name):
    for ext, kw in (("pdf", {}), ("png", {"dpi": 300})):
        fig.savefig(os.path.join(HERE, f"{name}.{ext}"), bbox_inches="tight", facecolor=SURF, **kw)
    plt.close(fig)


def stacked_h(ax, rows, order, total=None, label_min=18):
    """Horizontal stacked bars, 2px surface gaps between segments, direct value labels."""
    y = list(range(len(rows)))[::-1]
    for yi, (name, vals) in zip(y, rows):
        left = 0
        for v, verdict in zip(vals, order):
            if v:
                ax.barh(yi, v, left=left, height=0.56, color=VERDICT_COLOR[verdict],
                        edgecolor=SURF, linewidth=1.2)
                if v >= label_min:
                    ax.text(left + v / 2, yi, f"{v}", ha="center", va="center", fontsize=7.5,
                            color=INK)
            left += v
    ax.set_yticks(y)
    ax.set_yticklabels([r[0] for r in rows])
    ax.tick_params(axis="y", length=0)
    if total:
        ax.set_xlim(0, total)
    ax.xaxis.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def legend_verdicts(ax, order, above=False, **kw):
    from matplotlib.patches import Patch
    where = dict(loc="lower left", bbox_to_anchor=(0, 1.02)) if above else \
        dict(loc="upper left", bbox_to_anchor=(0, -0.18))
    ax.legend(handles=[Patch(color=VERDICT_COLOR[v], label=v) for v in order],
              ncol=len(order), **where, fontsize=7.5,
              handlelength=1.1, columnspacing=1.0, **kw)


def fig_pipeline():
    """Fig. 1: architecture. The trusted checker is drawn with a heavy outline."""
    fig, ax = plt.subplots(figsize=(7.4, 3.3))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 46)
    ax.axis("off")

    def box(x, y, w, h, title, sub="", fill="#f4f7fd", edge=SLOT[0], lw=1.0):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.3,rounding_size=1.0",
                                    facecolor=fill, edgecolor=edge, linewidth=lw))
        ax.text(x + w / 2, y + h - 1.6, title, ha="center", va="top", fontsize=7.2,
                fontweight="bold", color=INK, linespacing=1.15)
        if sub:
            ax.text(x + w / 2, y + 1.6, sub, ha="center", va="bottom", fontsize=6.1, color=INK2,
                    linespacing=1.25)

    def arrow(x1, y1, x2, y2, text="", tx=None, ty=None):
        ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=8,
                                     color=INK2, linewidth=0.9, shrinkA=1, shrinkB=1))
        if text:
            ax.text(tx if tx is not None else (x1 + x2) / 2, ty if ty is not None else (y1 + y2) / 2,
                    text, ha="center", va="center", fontsize=5.9, color=INK2, style="italic",
                    bbox=dict(boxstyle="round,pad=0.15", facecolor=SURF, edgecolor="none"))

    box(0.5, 30, 17, 13, "Sigma rule R", "YAML: selections,\nfilters, condition")
    box(0.5, 8, 17, 13, "ArgFuscator\nprofile p", "10 modifiers;\n71 profiles, 68 tools")
    box(22, 30, 17.5, 13, "Assignment\nlanguages Lᵥ", "one per realisable v\n(Def. 1, Thm. 1)")
    box(22, 8, 17.5, 13, "Generator\nmodel τ⁺", "chain of SFTs (Def. 3)\nchecked by E12")
    box(44, 17, 18, 17, "Decision\nprocedure", "τ⁺(Lᵥ ∩ D) ⊆ Lᵥ ?\nrefinement, exact\nre-check (§4)")
    box(72.5, 32.5, 27, 11, "EVADABLE + witness", "replayed independently;\nrealised by real generator (E13)",
        fill="#fff4ee", edge=SLOT[1])
    box(72.5, 18, 27, 10.5, "ROBUST, or least\nrepair ρ(L)", "certificate producer (§6)")
    box(72.5, 1.5, 27, 12, "pcc-check\n(extracted from Coq)", "VERIFIED, REJECTED or\nMALFORMED; trust base (§6.4)",
        fill="#eefaf6", edge=SLOT[2], lw=2.0)
    box(44, 1.5, 18, 11, "Clean-room\nbinder", "certificate ↔ rule (E8)", fill="#f7f7f7", edge=INK2)
    arrow(17.5, 36.5, 22, 36.5)
    arrow(17.5, 14.5, 22, 14.5)
    arrow(39.5, 36.5, 44, 30)
    arrow(39.5, 14.5, 44, 21)
    arrow(62, 30, 72.5, 38, "evasion", 66.2, 36.6)
    arrow(62, 23.2, 72.5, 23.2, "no escape", 67.2, 25.4)
    arrow(86, 18, 86, 13.5, "certificate", 92.5, 15.8)
    arrow(72.5, 7, 62, 7)
    save(fig, "fig_pipeline")


def _corpus(ax, d):
    c = d["corpus_e0"]
    rows = list(c["strata"].items())
    stacked_h(ax, rows, c["verdicts"], total=600)
    ax.set_xlabel("units (rule, tool, profile), trimmed domain, full attacker")
    legend_verdicts(ax, c["verdicts"], above=True)
    ev, tot = c["strata"][rows[0][0]][1], sum(rows[0][1])
    ax.text(590, 0, f"EVADABLE: {ev} of {tot} command-line units\n"
            f"({c['default_order_evadable']} also in the generator's default order)",
            fontsize=7, color=INK, ha="right", va="center")


def _funnel(ax, d):
    f = d["funnel"]["steps"]
    y = list(range(len(f)))[::-1]
    for yi, (name, v) in zip(y, f):
        ax.barh(yi, v, height=0.58, color=SLOT[0] if yi < 2 else "#9ec2ef", edgecolor=SURF)
        ax.text(v * 1.12, yi, f"{v}", va="center", fontsize=7.5, color=INK)
    ax.set_yticks(y)
    ax.set_yticklabels([n for n, _ in f], fontsize=7.2)
    ax.set_xscale("log")
    ax.set_xlim(1, 2500)
    ax.set_xticks([1, 10, 100, 1000])
    ax.set_xticklabels(["1", "10", "100", "1,000"])
    ax.minorticks_off()
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel("units (log scale)")


def fig_rq1(d):
    """Fig. 3: (a) E0 verdicts by stratum; (b) how few units are certified robust and non-trivial."""
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.0, 4.1),
                                 gridspec_kw={"height_ratios": [1, 1.15], "hspace": 0.85})
    _corpus(a1, d)
    a1.set_title("(a) Verdicts per stratum (E0)", loc="left", pad=22)
    _funnel(a2, d)
    a2.set_title("(b) From decided units to certified, non-trivial ROBUST units (E0, E10, E1-ii)",
                 loc="left")
    save(fig, "fig_rq1")


def fig_modifiers(d):
    m = d["modifiers_e15"]
    rows = m["rows"]
    fig, ax = plt.subplots(figsize=(4.6, 2.6))
    y = list(range(len(rows)))[::-1]
    for yi, (name, alone, only) in zip(y, rows):
        ax.barh(yi, alone, height=0.6, color="#9ec2ef", edgecolor=SURF)
        if only:
            ax.barh(yi, only, height=0.6, color=SLOT[0], edgecolor=SURF)
        ax.text(alone + 4, yi, f"{alone}", va="center", fontsize=7.2, color=INK)
    ax.set_yticks(y)
    ax.set_yticklabels([r[0] for r in rows])
    ax.tick_params(axis="y", length=0)
    ax.set_xlim(0, 420)
    ax.xaxis.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.set_xlabel(f"EVADABLE units evaded by the modifier alone (of {m['evadable_total']})")
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color="#9ec2ef", label="evades alone"),
                       Patch(color=SLOT[0], label="the only modifier that works alone")],
              loc="lower right", fontsize=7)
    save(fig, "fig_modifiers")


def fig_repairs(d):
    r = d["repairs"]["bars"]
    cats = ["certified", "resource-limited", "other error", "not reached"]
    col = {"certified": SLOT[0], "resource-limited": "#b8b8b8", "other error": SLOT[4],
           "not reached": "#dddddd"}
    fig, ax = plt.subplots(figsize=(7.0, 1.6))
    y = list(range(len(r)))[::-1]
    for yi, (name, v) in zip(y, r.items()):
        tot = sum(v.values())
        left = 0
        for k in cats:
            if v[k]:
                share = 100 * v[k] / tot
                ax.barh(yi, share, left=left, height=0.56, color=col[k], edgecolor=SURF, linewidth=1.2)
                if share > 6:
                    ax.text(left + share / 2, yi, f"{v[k]}", ha="center", va="center", fontsize=7.5,
                            color=SURF if k == "certified" else INK)
                left += share
    ax.set_yticks(y)
    ax.set_yticklabels(list(r))
    ax.tick_params(axis="y", length=0)
    ax.set_xlim(0, 100)
    ax.set_xlabel("share of units (%); a resource-limited unit is not evidence that no least repair exists")
    ax.xaxis.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=col[k], label=k) for k in cats], ncol=4, loc="upper left",
              bbox_to_anchor=(0, -0.42), fontsize=7.5, handlelength=1.1)
    save(fig, "fig_repairs")


def fig_conformance(d):
    """Fig. 5: rate of in-domain generator outputs the model misses. Zero cannot sit on a log
    axis, so zero counts are drawn as dots on a separate floor marked "0" below a break."""
    rows = d["conformance_e12"]["rows"]
    fig, ax = plt.subplots(figsize=(4.6, 2.4))
    x = range(len(rows))
    floor = 0.15
    for xi, (lab, miss, n, note) in zip(x, rows):
        if miss:
            rt = 1e6 * miss / n
            ax.bar(xi, rt, width=0.55, color=SLOT[1], edgecolor=SURF)
            ax.text(xi, rt * 1.25, f"{miss:,} of\n{n:,}", ha="center", va="bottom", fontsize=6.6,
                    color=INK)
        else:
            ax.plot(xi, floor, marker="o", markersize=7, color=SLOT[2], clip_on=False, zorder=3)
            ax.text(xi, floor * 2.0, f"0 of\n{n:,}", ha="center", va="bottom", fontsize=6.6,
                    color=INK)
    ax.set_yscale("log")
    ax.set_ylim(0.1, 1e5)
    ax.set_yticks([floor, 1, 10, 100, 1e3, 1e4, 1e5])
    ax.set_yticklabels(["0", "1", "10", "100", "1,000", "10,000", "100,000"], fontsize=7)
    ax.minorticks_off()
    # axis break between the zero floor and 1 per million
    for yb in (0.42, 0.5):
        ax.plot([-0.012, 0.012], [yb, yb * 1.12], transform=ax.get_yaxis_transform(),
                color=INK2, linewidth=0.9, clip_on=False)
    ax.set_xticks(list(x))
    ax.set_xticklabels([r[0] for r in rows], fontsize=7)
    ax.set_ylabel("in-domain outputs outside\nthe model, per million")
    ax.yaxis.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    save(fig, "fig_conformance")


def fig_baselines(d):
    """(a) verdicts under each baseline; (b) benign events flagged. Panel (b) uses neutral grey
    so it does not borrow the verdict colours of panel (a). H covers only 274 (rule, tool) pairs, on which it
    flags exactly what B0 flags; its bar is labelled so, not presented as a reduction."""
    b = d["baselines_e6"]
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.0, 4.6),
                                 gridspec_kw={"height_ratios": [1, 1.25], "hspace": 0.75})
    order = ["ROBUST", "EVADABLE", "UNDETERMINED", "TIMEOUT", "ERROR"]
    stacked_h(a1, list(b["verdicts"].items()), order, total=600, label_min=20)
    a1.set_title("(a) Verdicts on the 581 command-line units (E6)", loc="left", pad=22)
    a1.set_xlabel("units")
    legend_verdicts(a1, order, above=True)
    rows = b["fp_distinct_events"]
    y = list(range(len(rows)))[::-1]
    for yi, (name, v) in zip(y, rows):
        hard = name.startswith("H")
        a2.barh(yi, v, height=0.58, color="#b8b8b8", edgecolor=SURF)
        note = "   identical to B0 on the same 274 pairs (paired check)" if hard else ""
        a2.text(v * 1.3, yi, f"{v:,}{note}", va="center", fontsize=7, color=INK)
    a2.set_xscale("log")
    a2.set_xlim(1, 3e6)
    a2.set_xticks([1, 10, 100, 1e3, 1e4, 1e5, 1e6])
    a2.set_xticklabels(["1", "10", "100", "1,000", "10,000", "100,000", "1,000,000"], fontsize=7)
    a2.minorticks_off()
    a2.set_yticks(y)
    a2.set_yticklabels([r[0] for r in rows], fontsize=7.2)
    a2.tick_params(axis="y", length=0)
    a2.xaxis.grid(True, color=GRID, linewidth=0.6)
    a2.set_axisbelow(True)
    a2.set_title(f"(b) Distinct benign OpTC events flagged (of {b['optc_distinct_events']:,})",
                 loc="left")
    a2.set_xlabel("distinct events (log scale)")
    save(fig, "fig_baselines")


def _ins(w, pos, c="^"):
    """Insert character c before each 0-based position in pos (positions in the original w)."""
    out = []
    for i, ch in enumerate(w):
        out.append(c * pos.count(i))
        out.append(ch)
    return "".join(out)


def fig_example():
    """Running example (synthetic rule; the token 'loot' occurs in no SigmaHQ rule). Every
    mark is computed here by matching the command line against the rule's semantics."""
    import re
    base = "stash.exe -loot"
    k = base.index("loot")
    rows = [("matched by R", base),
            ("after one caret insertion (τ)", _ins(base, [k + 2])),
            ("after τ twice (iterated)", _ins(_ins(base, [k + 2]), [k + 1, k + 1, k + 4])),
            ("benign command line", r"notepad C:\logs\photo.txt")]

    def wildcard(pat):  # Sigma `contains` with wildcards: *x* , case-insensitive search
        rx = "".join(".*" if ch == "*" else "." if ch == "?" else re.escape(ch) for ch in pat)
        return lambda w: re.search(rx, w, re.I | re.S) is not None

    rules = [("original rule R", "CommandLine|contains:\n'loot'",
              lambda w: "loot" in w.lower()),
             ("wildcard repair", "CommandLine|contains:\n'l*o*o*t'", wildcard("l*o*o*t")),
             ("least repair ρ(L)", "CommandLine|re|i:\n" r"'l\^*o\^*o\^*t'",
              lambda w: re.search(r"l\^*o\^*o\^*t", w, re.I) is not None)]
    verdict = ["EVADABLE:\nrow 2 is a witness",
               "robust, but over-expands:\nflags the benign row\n(Thm. W)",
               "robust and least; τ-closed,\nso also least against\niterated τ (Prop. 4)"]
    fig, ax = plt.subplots(figsize=(7.4, 3.1))
    ax.set_xlim(0, 100)
    ax.set_ylim(-1.5, 39)
    ax.axis("off")
    x0, cw = 31, 23
    for j, (name, yaml, _) in enumerate(rules):
        cx = x0 + j * cw + cw / 2
        ax.text(cx, 37.6, name, ha="center", va="center", fontsize=7.4, fontweight="bold",
                color=INK)
        ax.text(cx, 33.4, yaml, ha="center", va="center", fontsize=6.2, linespacing=1.3, color=INK,
                family="DejaVu Sans Mono")
    ys = [27, 21.5, 16, 10.5]
    for (label, cl), y in zip(rows, ys):
        attack = not label.startswith("benign")
        ax.text(0.5, y + 1.3, label, ha="left", va="center", fontsize=6.4, color=INK2)
        ax.text(0.5, y - 1.2, cl, ha="left", va="center", fontsize=6.8, color=INK,
                family="DejaVu Sans Mono")
        for j, (_, _, match) in enumerate(rules):
            m = match(cl)
            good = m if attack else not m
            word = ("✓ detected" if m else "✗ missed") if attack else \
                ("✗ flagged" if m else "✓ not flagged")
            cx = x0 + j * cw + cw / 2
            ax.add_patch(FancyBboxPatch((cx - cw / 2 + 1.0, y - 2.0), cw - 2.0, 4.0,
                                        boxstyle="round,pad=0,rounding_size=0.8",
                                        facecolor="#eaf2fc" if good else "#fde6da",
                                        edgecolor=SLOT[0] if good else SLOT[1], linewidth=0.8))
            ax.text(cx, y, word, ha="center", va="center", fontsize=7, color=INK,
                    fontweight="normal" if good else "bold")
    for j, v in enumerate(verdict):
        ax.text(x0 + j * cw + cw / 2, 2.6, v, ha="center", va="center", fontsize=6.2,
                color=INK, linespacing=1.3)
    ax.plot([0.5, 99.5], [7.3, 7.3], color=GRID, linewidth=0.8)
    ax.plot([0.5, 99.5], [30.6, 30.6], color=GRID, linewidth=0.8)
    save(fig, "fig_example")


def fig_graphical_abstract(d):
    """Graphical abstract, 13 x 5 cm aspect. All numbers from figure_data.json."""
    c = d["corpus_e0"]
    cl = list(c["strata"].values())[0]
    ev, tot = cl[1], sum(cl)
    nontriv = d["funnel"]["steps"][-1][1]
    rep = list(d["repairs"]["bars"].values())[1]
    rtot = sum(rep.values())
    fig, ax = plt.subplots(figsize=(7.8, 3.0))
    fig.subplots_adjust(left=0.005, right=0.995, bottom=0.01, top=0.99)
    ax.set_xlim(0, 130)
    ax.set_ylim(0, 50)
    ax.axis("off")

    def panel(x, w, title, fill, edge):
        ax.add_patch(FancyBboxPatch((x, 2), w, 46, boxstyle="round,pad=0.3,rounding_size=1.5",
                                    facecolor=fill, edgecolor=edge, linewidth=1.2))
        ax.text(x + w / 2, 44.5, title, ha="center", va="top", fontsize=9, fontweight="bold",
                color=INK)

    panel(1, 38, "Rule meets obfuscator", "#f4f7fd", SLOT[0])
    ax.text(20, 36, "CommandLine|contains: 'loot'", ha="center", fontsize=6.6, color=INK,
            family="DejaVu Sans Mono")
    ax.text(20, 29.5, "stash.exe -loot", ha="center", fontsize=7.4, color=INK, family="DejaVu Sans Mono")
    ax.add_patch(FancyArrowPatch((20, 27.5), (20, 22.5), arrowstyle="-|>", mutation_scale=8, color=INK2))
    ax.text(23, 25, "caret insertion", fontsize=6.2, color=INK2, style="italic", va="center")
    ax.text(20, 19.5, "stash.exe -lo^ot", ha="center", fontsize=7.4, color=INK, family="DejaVu Sans Mono")
    ax.text(20, 14, "missed: an evasion", ha="center", fontsize=7, color=SLOT[1], fontweight="bold")
    ax.text(20, 7, "ArgFuscator: 10 modifiers,\n71 profiles of 68 tools", ha="center", fontsize=6.4,
            color=INK2, linespacing=1.25)

    panel(46, 38, "Decide robustness", "#f4f7fd", SLOT[0])
    left = 50
    width = 30
    for v, verdict in zip(cl, c["verdicts"]):
        wv = width * v / tot
        ax.add_patch(plt.Rectangle((left, 27), wv, 6, facecolor=VERDICT_COLOR[verdict],
                                   edgecolor=SURF, linewidth=0.8))
        left += wv
    ax.text(65, 36.5, f"{tot} SigmaHQ command-line units", ha="center", fontsize=6.8, color=INK)
    ax.text(54, 24.3, "robust", fontsize=5.6, color=SLOT[0], ha="center")
    ax.text(66, 24.3, "evadable", fontsize=5.6, color=SLOT[1], ha="center")
    ax.text(77.5, 24.3, "undecided", fontsize=5.6, color=INK2, ha="center")
    ax.text(65, 19.0, f"{ev} evadable", ha="center", fontsize=10, fontweight="bold", color=SLOT[1])
    ax.text(65, 13.5, f"{nontriv} certified robust for any\nfirst command-line token", ha="center",
            fontsize=6.8, color=INK, linespacing=1.25)
    ax.text(65, 7, "every evasion replayed;\nevery ROBUST verdict certified", ha="center",
            fontsize=6.4, color=INK2, linespacing=1.25)

    panel(91, 38, "Repair, with proof", "#eefaf6", SLOT[2])
    ax.text(110, 36, "least repair  ρ(L) = L ∪ τ(L)", ha="center", fontsize=7.4, color=INK)
    ax.text(110, 29.5, "certificates checked by a\nchecker extracted from Coq", ha="center",
            fontsize=6.8, color=INK, linespacing=1.25)
    ax.text(110, 20.5, f"{rep['certified']} of {rtot} units certified\nwithin the budget", ha="center",
            fontsize=7.4, color=INK, fontweight="bold", linespacing=1.25)
    ax.text(110, 9, "wildcard-only Sigma rules may\nhave no least repair (Theorem W)", ha="center",
            fontsize=6.4, color=INK2, linespacing=1.25)
    for x in (40.2, 85.2):
        ax.add_patch(FancyArrowPatch((x, 25), (x + 5.4, 25), arrowstyle="-|>", mutation_scale=10,
                                     color=INK2, linewidth=1.2))
    for ext, kw in (("pdf", {}), ("png", {"dpi": 300})):
        fig.savefig(os.path.join(HERE, f"graphical_abstract.{ext}"), facecolor=SURF, **kw)
    plt.close(fig)


def main():
    d = load()
    fig_pipeline()
    fig_example()
    fig_graphical_abstract(d)
    fig_rq1(d)
    fig_modifiers(d)
    fig_repairs(d)
    fig_conformance(d)
    fig_baselines(d)
    print("figures written to", HERE)


if __name__ == "__main__":
    main()
