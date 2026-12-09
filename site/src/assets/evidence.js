// Evidence charts. Data: assets/evidence.json, written by site/build.py from the confirmatory
// result file. Every chart has a legend or direct labels, a hover tooltip and a table view.
"use strict";
(function () {
  const NS = "http://www.w3.org/2000/svg";
  // Colours come from the stylesheet's tokens, so charts and page share one palette.
  const css = getComputedStyle(document.documentElement);
  const tok = (name) => css.getPropertyValue(name).trim();
  const INK = tok("--p-ink"), INK2 = tok("--p-muted"), GRID = "#e1e7ea", NEUTRAL = "#7b8ba0", BRAND = tok("--p-accent");
  const ERR = tok("--v-err");
  const VERDICT = { EQUIVALENT: tok("--v-eq"), BROADENED: tok("--v-broad"), NARROWED: tok("--v-narrow"), CHANGED: tok("--v-changed"), UNDETERMINED: tok("--v-und") };
  const nf = new Intl.NumberFormat("en-US");
  const n = (x) => nf.format(x);
  const pc = (a, b) => (b ? (100 * a / b).toFixed(1) + "%" : "–");

  function h(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k === "class") e.className = v; else if (k === "text") e.textContent = v; else e.setAttribute(k, v);
    }
    for (const c of kids.flat()) if (c != null) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
    return e;
  }
  function swatch(color) {   // CSSOM, not a style attribute: the site's CSP forbids inline styles
    const i = document.createElement("i");
    i.style.background = color;
    return i;
  }
  function s(tag, attrs) {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
    return e;
  }
  function text(x, y, str, attrs) {
    const t = s("text", Object.assign({ x, y, fill: INK2, "font-size": 12 }, attrs || {}));
    t.textContent = str;
    return t;
  }

  // A chart card: title, subtitle, optional legend, svg, tooltip, "show table" toggle.
  function card(root, title, sub, legend, rows, columns) {
    root.replaceChildren();
    root.append(h("h3", { text: title }));
    if (sub) root.append(h("p", { class: "sub", text: sub }));
    if (legend && legend.length) {
      root.append(h("div", { class: "legend", role: "list" }, legend.map(([label, color]) =>
        h("span", { role: "listitem" }, swatch(color), label))));
    }
    const tip = h("div", { class: "tip", role: "status" });
    tip.hidden = true;
    const holder = h("div", { class: "plot" });
    root.append(holder, tip);
    const tools = h("div", { class: "tools" });
    const button = h("button", { type: "button", "aria-expanded": "false", text: "Show table" });
    tools.append(button);
    root.append(tools);
    const table = h("div", { class: "table-wrap" }, h("table", {},
      h("thead", {}, h("tr", {}, columns.map((c, i) => h("th", { scope: "col", class: i ? "num" : "", text: c })))),
      h("tbody", {}, rows.map((r) => h("tr", {}, r.map((c, i) => h(i ? "td" : "th", i ? { class: "num", text: c } : { scope: "row", text: c })))))));
    table.hidden = true;
    root.append(table);
    button.addEventListener("click", () => {
      table.hidden = !table.hidden;
      button.textContent = table.hidden ? "Show table" : "Hide table";
      button.setAttribute("aria-expanded", String(!table.hidden));
    });
    return { holder, tip, root };
  }
  function hover(ctx, target, lines) {
    const show = (ev) => {
      ctx.tip.replaceChildren(...lines.map((l, i) => i === 0 ? h("b", { text: l }) : h("div", { text: l })));
      ctx.tip.hidden = false;
      const box = ctx.root.getBoundingClientRect();
      const x = (ev.touches ? ev.touches[0].clientX : ev.clientX) - box.left;
      const y = (ev.touches ? ev.touches[0].clientY : ev.clientY) - box.top;
      const w = ctx.tip.offsetWidth;
      ctx.tip.style.left = Math.max(8, Math.min(x + 14, box.width - w - 8)) + "px";
      ctx.tip.style.top = (y + 16) + "px";
      target.classList.add("hover");
    };
    const hide = () => { ctx.tip.hidden = true; target.classList.remove("hover"); };
    target.addEventListener("pointermove", show);
    target.addEventListener("pointerleave", hide);
    target.setAttribute("tabindex", "0");
    target.setAttribute("role", "img");
    target.setAttribute("aria-label", lines.join(". "));
    target.addEventListener("focus", () => {
      const r = target.getBoundingClientRect();
      show({ clientX: r.left + Math.min(r.width / 2, 240), clientY: r.top + r.height / 2 });
    });
    target.addEventListener("blur", hide);
  }
  // Rounded data end, square at the baseline: a bar from x0 of width w.
  function barPath(x0, y, w, hgt, round) {
    const r = Math.min(4, w / 2, hgt / 2);
    if (!round || w < 2) return `M${x0},${y}h${Math.max(w, 0)}v${hgt}h${-Math.max(w, 0)}z`;
    return `M${x0},${y}h${w - r}a${r},${r} 0 0 1 ${r},${r}v${hgt - 2 * r}a${r},${r} 0 0 1 ${-r},${r}h${-(w - r)}z`;
  }

  // Horizontal bars, one series. items: [{label, value, color?, note?, tip: [...]}]
  // Drawn at the card's real width so text stays 12 px; narrow cards put labels above the bars.
  function frame(ctx) {
    const W = Math.max(280, Math.round(ctx.holder.clientWidth || 640));
    return { W, narrow: W < 520 };
  }
  function hbars(ctx, items, opts) {
    const { W, narrow } = frame(ctx);
    const labelW = narrow ? 0 : Math.min(opts.labelW || 170, W * 0.36);
    const valueW = narrow ? Math.min(150, W * 0.45) : (opts.valueW || 120);
    const rowH = narrow ? 44 : 30, barH = narrow ? 12 : 16, top = narrow ? 18 : 4;
    const H = items.length * rowH + top + 4;
    const max = opts.max || Math.max(...items.map((d) => d.value));
    const plotW = W - labelW - valueW;
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "group", "aria-label": opts.aria });
    if (!narrow) svg.append(s("line", { x1: labelW, x2: labelW, y1: 0, y2: H - 4, stroke: GRID }));
    items.forEach((d, i) => {
      const y = top + i * rowH;
      const g = s("g", { class: "row" });
      const w = Math.max(d.value > 0 ? 2 : 0, plotW * d.value / max);
      const vl = d.valueLabel || n(d.value);
      if (narrow) g.append(text(0, y - 5, d.label, { fill: INK, "font-size": 12.5 }));
      else g.append(text(labelW - 10, y + barH - 3, d.label, { "text-anchor": "end", fill: INK, "font-size": 12.5 }));
      g.append(s("path", { class: "mark", d: barPath(labelW, y, w, barH, true), fill: d.color || NEUTRAL }));
      g.append(text(labelW + w + 8, y + barH - 2, vl, { fill: INK, "font-weight": 600 }));
      if (d.note) g.append(text(labelW + w + 8 + 7.4 * vl.length + 6, y + barH - 2, d.note, { fill: INK2 }));
      const hit = s("rect", { class: "hit", x: 0, y: y - (narrow ? 18 : 7), width: W, height: rowH, fill: "transparent" });
      g.append(hit);
      hover(ctx, g, d.tip);
      svg.append(g);
    });
    ctx.holder.append(svg);
  }

  // 100 % (or absolute) stacked horizontal bars. rows: [{label, parts: [{key, value}]}]
  function stacked(ctx, rows, keys, colors, opts) {
    const { W, narrow } = frame(ctx);
    const labelW = narrow ? 0 : Math.min(opts.labelW || 150, W * 0.3), gap = 2;
    const rowH = narrow ? 46 : 34, barH = narrow ? 16 : 18, top = narrow ? 18 : 4;
    const right = narrow ? 44 : (opts.right || 64);
    const H = rows.length * rowH + top + 20;
    const plotW = W - labelW - right;
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "group", "aria-label": opts.aria });
    for (const t of (narrow ? [0, 0.5, 1] : [0, 0.25, 0.5, 0.75, 1])) {
      const x = labelW + plotW * t;
      svg.append(s("line", { x1: x, x2: x, y1: 0, y2: H - 20, stroke: GRID }));
      svg.append(text(x, H - 6, opts.absolute ? n(Math.round(opts.absolute * t)) : Math.round(t * 100) + "%",
        { "text-anchor": narrow && t === 0 ? "start" : narrow && t === 1 ? "end" : "middle", "font-size": 11 }));
    }
    rows.forEach((row, i) => {
      const y = top + i * rowH;
      const total = opts.absolute || row.parts.reduce((a, p) => a + p.value, 0);
      const sum = row.parts.reduce((a, p) => a + p.value, 0);
      const la = { fill: INK, "font-size": 12.5, "font-weight": row.strong ? 650 : 400 };
      if (narrow) svg.append(text(0, y - 5, row.label, la));
      else svg.append(text(labelW - 10, y + barH - 4, row.label, Object.assign({ "text-anchor": "end" }, la)));
      let x = labelW;
      const visible = row.parts.filter((p) => p.value > 0);
      visible.forEach((p, j) => {
        const w = plotW * p.value / total;
        const last = j === visible.length - 1;
        const seg = s("path", { class: "mark", d: barPath(x, y, Math.max(w - (last ? 0 : gap), 1), barH, last), fill: colors[p.key] });
        const g = s("g", {});
        g.append(seg);
        g.append(s("rect", { class: "hit", x, y: y - 6, width: Math.max(w, 6), height: barH + 12, fill: "transparent" }));
        hover(ctx, g, [row.label + " · " + (opts.names ? opts.names[p.key] : p.key), n(p.value) + " (" + pc(p.value, sum) + " of the row)"]);
        svg.append(g);
        x += w;
      });
      svg.append(text(labelW + plotW + 6, y + barH - 4, n(sum), { fill: INK2 }));
    });
    ctx.holder.append(svg);
  }

  // ---------------------------------------------------------------------------------------
  const charts = {
    verdicts(root, d) {
      const v = d.confirmatory.history.verdicts, total = d.confirmatory.history.detection_edits;
      const order = ["EQUIVALENT", "BROADENED", "NARROWED", "CHANGED", "UNDETERMINED"];
      const meaning = { EQUIVALENT: "same events matched", BROADENED: "matches more, loses nothing", NARROWED: "loses detections, gains nothing",
                        CHANGED: "loses some, gains others", UNDETERMINED: "not decided; RuleProof abstained" };
      const ctx = card(root, "Verdicts on " + n(total) + " detection-changing edits", "Each decided direction is backed by a replayed example event or a refutation.",
        null, order.map((k) => [k, n(v[k]), pc(v[k], total)]), ["Verdict", "Edits", "Share"]);
      hbars(ctx, order.map((k) => ({ label: k.charAt(0) + k.slice(1).toLowerCase(), value: v[k], color: VERDICT[k], note: pc(v[k], total),
        tip: [k, n(v[k]) + " edits · " + pc(v[k], total), meaning[k]] })), { aria: "Bar chart of verdicts", labelW: 120 });
    },
    undetermined(root, d) {
      const u = d.confirmatory.history.undetermined_by_class;
      const keys = Object.keys(u).sort((a, b) => u[b] - u[a]);
      const total = keys.reduce((a, k) => a + u[k], 0);
      const why = { "scope-change": "the log source changed; comparing needs a field mapping", "invalid-sigma": "one version is not valid Sigma",
        unsupported: "a construct outside the supported fragment", "collection-shape": "a rule collection changed shape",
        resource: "the 5-second budget ran out", "refused-by-design": "a construct RuleProof deliberately refuses" };
      const ctx = card(root, "Why " + n(total) + " edits stayed undetermined", "RuleProof abstains instead of guessing.",
        null, keys.map((k) => [k, n(u[k]), why[k] || ""]), ["Cause", "Edits", "Meaning"]);
      hbars(ctx, keys.map((k) => ({ label: k, value: u[k], tip: [k, n(u[k]) + " edits", why[k] || ""] })), { aria: "Bar chart of undetermined causes", labelW: 130, valueW: 70 });
    },
    coverage(root, d) {
      const c = d.confirmatory.history.coverage_definitions;
      const keys = Object.keys(c);
      const ctx = card(root, "Coverage under four ways of counting edits", "The same rows, partitioned as in 1.0.0rc3 (A) and as in 1.0.0rc2 (B–D).",
        null, keys.map((k) => [k, n(c[k].decided) + " of " + n(c[k].total), pc(c[k].decided, c[k].total)]), ["Definition", "Decided", "Share"]);
      hbars(ctx, keys.map((k, i) => ({ label: k.slice(0, 2) + (i === 0 ? " 1.0.0rc3" : " 1.0.0rc2 variant"), value: 100 * c[k].decided / c[k].total, max: 100,
        valueLabel: pc(c[k].decided, c[k].total), color: i === 0 ? BRAND : NEUTRAL, tip: [k, n(c[k].decided) + " of " + n(c[k].total) + " decided"] })),
        { aria: "Coverage by definition", labelW: 170, max: 100 });
    },
    checks(root, d) {
      const c = d.confirmatory.checks, b = d.browser;
      const oh = c.oracle_history.directions;
      const agreeH = oh["rp=UNSAT oracle=UNSAT"] + oh["rp=SAT oracle=SAT"];
      const forged = c.checker2.forged_reordered_rejected_by_both + c.forged_semantic["claim-equivalent / ruleproof"].rejected;
      const items = [
        ["Z3 re-solves refutations", c.z3.confirmed, "UNSAT directions confirmed", "Z3 on a separately written SMT encoding; " + n(c.z3.not_encodable) + " not encodable, " + n(c.z3.unknown) + " unknown to Z3"],
        ["Separate oracle: history", agreeH, "directions decided by both", n(c.oracle_history.pairs) + " edits; " + n(c.oracle_history.replay["rp_witness_in_oracle: ok"]) + " RuleProof example events replayed by the oracle"],
        ["Certificates checked", c.certificates.verified, "verified by the separate checker", n(c.certificates.outside) + " verdicts outside the certificate fragment or budget"],
        ["Separate oracle: corpus", c.oracle_corpus.counts["rp=SAT oracle=SAT"], "rules satisfiable in both", n(c.oracle_corpus.rules) + " SigmaHQ rules"],
        ["RSigma replays events", c.rsigma.A_rsigma_fires + c.rsigma.B_agree, "example events RSigma 0.28 agrees with", n(c.rsigma.A_rsigma_fires) + " corpus events fire; " + n(c.rsigma.B_agree) + " of " + n(c.rsigma.B_directions) + " history directions agree; " + n(c.rsigma.B_error) + " RSigma errors"],
        ["Forged certificates", forged, "rejected by both checkers", "rule order reversed on " + n(c.checker2.forged_reordered) + "; a true claim relabelled as a false one on " + n(c.forged_semantic["claim-equivalent / ruleproof"].rejected)],
        ["Browser engine", b.same_verdict, "edits with the native verdict", n(b.pairs) + " edits; the rest undecided on one side within the time budget"],
      ];
      const ctx = card(root, "Answers checked, and contradictions found", "Bar length: answers each check covered. Contradictions: 0 in every row.",
        null, items.map((r) => [r[0], n(r[1]), "0", r[2]]), ["Check", "Answers checked", "Contradictions", "What was compared"]);
      hbars(ctx, items.map((r, i) => ({ label: r[0], value: r[1], color: i === items.length - 1 ? BRAND : NEUTRAL, note: "0 contradictions",
        tip: [r[0], n(r[1]) + " " + r[2], r[3], "Contradictions: 0"] })), { aria: "Cross-check coverage", labelW: 190, valueW: 190 });
    },
    proxy(root, d) {
      const tables = d.confirmatory.proxy.tables;
      const names = { structural: "Structural value diff", ratchet: "Exclusion Ratchet criterion", pysigma: "pySigma query identity" };
      const keys = ["EQUIVALENT", "BROADENED", "NARROWED", "CHANGED"];
      root.replaceChildren();
      const pick = h("div", { class: "segmented small", role: "radiogroup", "aria-label": "Proxy" });
      const body = h("div", {});
      Object.keys(names).forEach((k, i) => {
        const id = "proxy-" + k;
        const input = h("input", { type: "radio", name: "proxy", id, value: k });
        if (i === 0) input.checked = true;
        input.addEventListener("change", () => draw(k));
        pick.append(input, h("label", { for: id, text: names[k] }));
      });
      root.append(pick, body);
      function draw(which) {
        const t = tables[which];
        const labels = [...new Set(Object.keys(t).map((k) => k.split(" | ")[0]))];
        const rows = labels.map((l) => ({ label: l, parts: keys.map((k) => ({ key: k, value: t[l + " | " + k] || 0 })) }));
        const ctx = card(body, names[which] + " vs what RuleProof proved", "Rows: the proxy’s label. Segments: RuleProof’s witnessed or refuted verdict.",
          keys.map((k) => [k.charAt(0) + k.slice(1).toLowerCase(), VERDICT[k]]),
          rows.map((r) => [r.label, ...r.parts.map((p) => n(p.value))]), ["Proxy label", ...keys]);
        stacked(ctx, rows, keys, VERDICT, { aria: "Proxy labels against proven verdicts", labelW: 110 });
        stagger(body);
      }
      draw("structural");
    },
    holdout(root, d) {
      const r = d.confirmatory.rsac_holdout;
      const tools = ["ruleproof", "always-first", "random", "always-unknown"];
      const label = { ruleproof: "RuleProof", "always-first": "Always first verdict", random: "Random", "always-unknown": "Always abstain" };
      const keys = ["correct", "nowitness", "incorrect", "justified", "unjustified"];
      const names = { correct: "Strict-correct", nowitness: "Right verdict, example event missing or invalid", incorrect: "Incorrect",
                      justified: "Justified abstention", unjustified: "Unjustified abstention" };
      const colors = { correct: VERDICT.EQUIVALENT, nowitness: VERDICT.BROADENED, incorrect: ERR, justified: VERDICT.UNDETERMINED, unjustified: VERDICT.NARROWED };
      const rows = tools.filter((t) => r[t]).map((t) => {
        const x = r[t];
        return { label: label[t], strong: t === "ruleproof", parts: [
          { key: "correct", value: x.correct_definitive_strict },
          { key: "nowitness", value: x.definitive - x.correct_definitive_strict - x.incorrect },
          { key: "incorrect", value: x.incorrect },
          { key: "justified", value: x.justified_abstention },
          { key: "unjustified", value: x.unjustified_abstention }] };
      });
      const total = r.ruleproof.n;
      const ctx = card(root, "Answers on " + n(total) + " held-out items", "RuleProof against three reference strategies on the same items.",
        keys.map((k) => [names[k], colors[k]]), rows.map((row) => [row.label, ...row.parts.map((p) => n(p.value))]),
        ["Tool", ...keys.map((k) => names[k])]);
      stacked(ctx, rows, keys, colors, { aria: "Held-out benchmark outcomes", labelW: 150, absolute: total, names });
    },
    browser(root, d) {
      const b = d.browser;
      const o = b.outcomes, rep = b.browser_witnesses_replayed_natively || {};
      const items = Object.keys(o).sort((a, c) => o[c] - o[a]).map((k) => ({ label: k, value: o[k], color: k === "same verdict" ? BRAND : NEUTRAL,
        note: pc(o[k], b.pairs), tip: [k, n(o[k]) + " of " + n(b.pairs) + " edits"] }));
      items.push({ label: "contradictions", value: b.contradictions, color: ERR, note: "", tip: ["Contradictions", "a verdict that disagrees with the native engine in a decided direction, or an example event the native matcher rejects: " + n(b.contradictions)] });
      const ctx = card(root, "Browser against native on " + n(b.pairs) + " edits", b.runtime + "; " + n(rep.valid || 0) + " browser example events replayed natively, " + n(rep.INVALID || 0) + " rejected.",
        null, items.map((i) => [i.label, n(i.value), pc(i.value, b.pairs)]), ["Outcome", "Edits", "Share"]);
      hbars(ctx, items, { aria: "Browser and native verdict agreement", labelW: 240, valueW: 110 });
    },
    ablation(root, d) {
      const rows = d.confirmatory.ablation;
      const base = rows.find((x) => x.disabled === "none").seconds;
      const ctx = card(root, "Whole-corpus wall time (" + n(3164) + " rules)", "One laptop; indicative only.", null,
        rows.map((x) => [x.disabled === "none" ? "nothing disabled" : x.disabled, x.seconds.toFixed(1) + " s", (x.seconds / base).toFixed(1) + "×"]),
        ["Disabled", "Wall time", "Relative"]);
      hbars(ctx, rows.map((x) => ({ label: x.disabled === "none" ? "nothing disabled" : x.disabled.replaceAll(",", " + "), value: x.seconds, valueLabel: x.seconds.toFixed(0) + " s",
        note: x.disabled === "none" ? "" : (x.seconds / base).toFixed(1) + "×", color: x.disabled === "none" ? BRAND : NEUTRAL,
        tip: [x.disabled === "none" ? "All optimisations on" : "Disabled: " + x.disabled, x.seconds.toFixed(1) + " s wall", (x.seconds / base).toFixed(2) + "× the full engine"] })),
        { aria: "Ablation wall times", labelW: 200, valueW: 110 });
    },
  };

  // The page's one reveal: bars grow once when their chart scrolls into view.
  function stagger(root) {
    root.querySelectorAll(".mark").forEach((m, i) => m.style.setProperty("--d", Math.min(i * 30, 480) + "ms"));
  }
  if ("IntersectionObserver" in window) {
    const io = new IntersectionObserver((entries) => entries.forEach((e) => {
      if (e.isIntersecting) { e.target.classList.add("grow"); io.unobserve(e.target); }
    }), { threshold: 0.2 });
    document.querySelectorAll("[data-chart]").forEach((c) => io.observe(c));
  }
  let data = null, lastWidth = 0, timer = null;
  function drawAll() {
    lastWidth = window.innerWidth;
    document.querySelectorAll("[data-chart]").forEach((root) => {
      try { charts[root.dataset.chart](root, data); stagger(root); }
      catch (e) { root.textContent = "This chart could not be drawn: " + e.message; }
    });
  }
  fetch("assets/evidence.json").then((r) => r.json()).then((d) => { data = d; drawAll(); }).catch(() => {
    document.querySelectorAll("[data-chart]").forEach((root) => { root.textContent = "The evidence data could not be loaded."; });
  });
  // charts are drawn at their real width, so redraw when the width changes noticeably
  window.addEventListener("resize", () => {
    clearTimeout(timer);
    timer = setTimeout(() => { if (data && Math.abs(window.innerWidth - lastWidth) > 40) drawAll(); }, 200);
  });
})();
