// RuleProof playground: the page side. The analysis runs in engine-worker.js (the release wheel on
// Pyodide); this file manages the editors, the worker's lifetime and the report. Every value that
// comes from a rule or from the engine is inserted as text (textContent), never as markup.
"use strict";
(function () {
  const HARD_LIMIT_MS = 12000;     // the engine's own budget is 5 s; past this the worker is replaced
  const MAX_BYTES = 64 * 1024;
  const $ = (id) => document.getElementById(id);
  const ui = {
    engine: $("engine"), engineState: $("engine-state"), engineIcon: $("engine-icon"), example: $("example"),
    a: $("rule-a"), b: $("rule-b"), gutterA: $("gutter-a"), gutterB: $("gutter-b"), countA: $("count-a"), countB: $("count-b"),
    labelA: $("label-a"), editors: $("editors"), editorB: $("editor-b"), run: $("run"), status: $("status"), result: $("result"),
  };
  const enc = new TextEncoder();
  let examples = [], worker = null, engineInfo = null, seq = 0, booting = null, mode = "diff";
  const pending = new Map();

  // ---- DOM helpers (text only) --------------------------------------------------------------
  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else node.setAttribute(k, v === true ? "" : v);
    }
    for (const c of children.flat()) if (c != null) node.append(c instanceof Node ? c : document.createTextNode(String(c)));
    return node;
  }
  const svgNS = "http://www.w3.org/2000/svg";
  function icon(kind) {
    const s = document.createElementNS(svgNS, "svg");
    s.setAttribute("viewBox", "0 0 16 16");
    s.setAttribute("aria-hidden", "true");
    s.classList.add("tick", kind === "yes" ? "tick-yes" : "tick-no");
    const p = document.createElementNS(svgNS, "path");
    p.setAttribute("d", kind === "yes" ? "M3 8.5l3 3 7-7" : "M4 4l8 8M12 4l-8 8");
    p.setAttribute("fill", "none"); p.setAttribute("stroke", "currentColor"); p.setAttribute("stroke-width", "2");
    p.setAttribute("stroke-linecap", "round"); p.setAttribute("stroke-linejoin", "round");
    s.append(p);
    return s;
  }
  function relation(kind) {           // fixed markup from relation.js, no rule content inside
    const holder = el("div");
    holder.innerHTML = window.RuleProofRelation.markup(kind);
    return holder.firstChild;
  }
  const bytes = (text) => enc.encode(text).length;
  const kib = (n) => (n < 1024 ? n + " B" : (n / 1024).toFixed(1) + " KiB");

  // ---- engine lifetime ------------------------------------------------------------------------
  function setEngine(state, text) {
    ui.engine.className = "engine" + (state ? " " + state : "");
    ui.engineState.textContent = text;
    const ring = ui.engineIcon;
    ring.replaceChildren();
    const make = (d, extra) => { const p = document.createElementNS(svgNS, d.tag); for (const [k, v] of Object.entries(d.a)) p.setAttribute(k, v); ring.append(p); if (extra) ring.classList.add(extra); };
    ring.classList.remove("spin");
    if (state === "busy") make({ tag: "circle", a: { cx: 8, cy: 8, r: 6, fill: "none", stroke: "currentColor", "stroke-width": 1.6, "stroke-dasharray": "26 12" } }, "spin");
    else if (state === "ready") make({ tag: "path", a: { d: "M3 8.5l3 3 7-7", fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round" } });
    else if (state === "failed") make({ tag: "path", a: { d: "M4 4l8 8M12 4l-8 8", fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round" } });
    else make({ tag: "circle", a: { cx: 8, cy: 8, r: 6, fill: "none", stroke: "currentColor", "stroke-width": 1.6 } });
  }
  function spawn() {
    worker = new Worker("assets/engine-worker.js");
    worker.onmessage = (e) => {
      const msg = e.data, entry = pending.get(msg.id);
      if (!entry) return;
      pending.delete(msg.id);
      clearTimeout(entry.timer);
      msg.ok ? entry.resolve(msg) : entry.reject(new Error(msg.error));
    };
    worker.onerror = (e) => {
      e.preventDefault();
      for (const entry of pending.values()) { clearTimeout(entry.timer); entry.reject(new Error("The engine stopped unexpectedly" + (e.message ? ": " + e.message : "."))); }
      pending.clear();
    };
  }
  function request(payload, limit) {
    return new Promise((resolve, reject) => {
      const id = ++seq;
      const timer = limit ? setTimeout(() => {
        pending.delete(id);
        restart();
        reject(new Error("Stopped after " + limit / 1000 + " seconds. The engine was restarted; try a smaller rule."));
      }, limit) : null;
      pending.set(id, { resolve, reject, timer });
      worker.postMessage(Object.assign({ id }, payload));
    });
  }
  function boot() {
    if (booting) return booting;
    if (!worker) spawn();
    const t0 = performance.now();
    setEngine("busy", "Loading the engine (about 14 MB, once)");
    booting = request({ type: "init" }, 0).then((msg) => {
      engineInfo = Object.assign({}, msg.info, { manifest: msg.manifest });
      setEngine("ready", "RuleProof " + engineInfo.version + " ready in " + ((performance.now() - t0) / 1000).toFixed(1) + " s");
      return engineInfo;
    }, (err) => {
      booting = null;
      setEngine("failed", "The engine did not load");
      throw err;
    });
    return booting;
  }
  function restart() {
    if (worker) worker.terminate();
    worker = null; booting = null; engineInfo = null;
    for (const entry of pending.values()) clearTimeout(entry.timer);
    pending.clear();
    boot().catch(() => {});
  }

  // ---- editors --------------------------------------------------------------------------------
  function changedLines(mine, theirs) {
    // Lines of `mine` that are not part of the longest common subsequence with `theirs`.
    const n = mine.length, m = theirs.length;
    if (n * m > 250000) return new Set();
    const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--)
      dp[i][j] = mine[i] === theirs[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    const out = new Set();
    let i = 0, j = 0;
    while (i < n && j < m) {
      if (mine[i] === theirs[j]) { i++; j++; } else if (dp[i + 1][j] >= dp[i][j + 1]) { out.add(i); i++; } else j++;
    }
    while (i < n) out.add(i++);
    return out;
  }
  function paintGutter(gutter, text, other, cls) {
    const lines = text.split("\n");
    const marks = mode === "diff" ? changedLines(lines, other.split("\n")) : new Set();
    gutter.replaceChildren(...lines.map((_, i) => el("span", { class: marks.has(i) ? cls : null, text: String(i + 1) })));
  }
  function refreshEditors() {
    for (const [area, out] of [[ui.a, ui.countA], [ui.b, ui.countB]]) {
      const n = bytes(area.value);
      out.textContent = kib(n) + (n > MAX_BYTES ? ", over the 64 KiB limit" : "");
      out.classList.toggle("over", n > MAX_BYTES);
    }
    paintGutter(ui.gutterA, ui.a.value, ui.b.value, "del");
    paintGutter(ui.gutterB, ui.b.value, ui.a.value, "add");
    syncScroll();
  }
  function syncScroll() {
    ui.gutterA.scrollTop = ui.a.scrollTop;
    ui.gutterB.scrollTop = ui.b.scrollTop;
  }
  function setMode(next, keepExample) {
    mode = next;
    const radio = $("mode-" + next);
    if (radio) radio.checked = true;
    ui.editors.classList.toggle("single", mode === "check");
    ui.editorB.hidden = mode === "check";
    ui.labelA.textContent = mode === "check" ? "Rule" : "Old version";
    ui.run.textContent = mode === "check" ? "Check rule" : "Compare versions";
    if (!keepExample) fillExamples();
  }
  function fillExamples(selected) {
    ui.example.replaceChildren(...examples.filter((x) => x.mode === mode).map((x) => el("option", { value: x.key, text: x.label })));
    if (selected) ui.example.value = selected;
    loadExample(ui.example.value);
  }
  function loadExample(key) {
    const x = examples.find((e) => e.key === key);
    if (!x) return;
    ui.a.value = x.a;
    if (x.b != null) ui.b.value = x.b;
    refreshEditors();
    ui.result.replaceChildren(el("div", { class: "empty" }, el("strong", { text: x.label }), el("span", { text: x.note || "Run the analysis to see the result." })));
    ui.status.textContent = "";
    ui.status.classList.remove("error");
  }

  // ---- report -----------------------------------------------------------------------------------
  const VERDICT_TEXT = {
    EQUIVALENT: "Both versions match exactly the same events. Refuted in both directions; no event separates them.",
    BROADENED: "The new version matches every event the old one matched, and more. No detection was lost.",
    NARROWED: "The new version matches only events the old one matched, and not all of them. Detections were lost.",
    CHANGED: "Each version matches events the other does not: detections were lost and new matches were added.",
    UNDETERMINED: "At least one direction was not decided within the budget or the supported fragment. RuleProof does not guess.",
  };
  const title = (v) => v.charAt(0) + v.slice(1).toLowerCase();
  function eventTable(witness) {
    const keys = Object.keys(witness).sort();
    return el("table", { class: "kv" }, el("tbody", {}, keys.length
      ? keys.map((k) => el("tr", {}, el("td", { text: k }), el("td", { text: JSON.stringify(witness[k]) })))
      : [el("tr", {}, el("td", { colspan: "2", text: "(an event with no fields)" }))]));
  }
  function direction(name, r, found, none) {
    const box = el("div", { class: "direction" }, el("h3", { text: name }));
    if (r.status === "SAT") {
      box.append(el("p", {}, el("span", { class: "state", text: "Found. " }), found));
      box.append(eventTable(r.witness || {}));
      box.append(el("p", { class: "replay" }, el("span", {}, icon("yes"), r.witness_confirmed ? "Confirmed by the separate matcher" : "Replay pending")));
    } else if (r.status === "UNSAT") {
      box.append(el("p", {}, el("span", { class: "state", text: "None. " }), none));
    } else {
      box.append(el("p", {}, el("span", { class: "state", text: "Not decided. " }), (r.reasons && r.reasons.length ? r.reasons.join("; ") : "No reason was reported.")));
    }
    return box;
  }
  function summary(word, cls, kind, text, extra) {
    return el("div", { class: "report-summary" },
      el("p", { class: "verdict " + cls, text: word }), el("p", { class: "verdict-line", text }), relation(kind), ...(extra || []));
  }
  function renderDiff(out, a, b) {
    const v = out.verdict;
    const extra = [];
    if (out.logsource_change) {
      const lc = out.logsource_change;
      extra.push(el("p", { class: "notice" }, "The log source changed from " + JSON.stringify(lc.before) + " to " + JSON.stringify(lc.after) +
        ". Comparing different log sources needs a field mapping, so the verdict stays undetermined. Comparing the detection logic alone gives " + title(String(lc.detection_logic)) + "."));
    }
    for (const k of ["old", "new"]) if ((out.fires || {})[k] === "UNSAT") extra.push(el("p", { class: "notice warn", text: "The " + k + " version can never fire: no event satisfies its condition." }));
    const detail = el("div", { class: "report-detail" }, el("div", { class: "directions" },
      direction("Lost detections", out.lost_detections, "An event the old version matches and the new one does not.", "Proved: every event the old version matches, the new one matches too."),
      direction("New matches", out.new_matches, "An event the new version matches and the old one did not.", "Proved: the new version matches nothing the old one did not.")));
    const claims = { EQUIVALENT: ["equivalent", [["old.yml", a], ["new.yml", b]], "the two versions match the same events"],
                     BROADENED: ["subsumes", [["old.yml", a], ["new.yml", b]], "every match of the old version is a match of the new one"],
                     NARROWED: ["subsumes", [["new.yml", b], ["old.yml", a]], "every match of the new version is a match of the old one"] };
    const card = [el("div", { class: "report-main" }, summary(title(v), "v-" + v, v, VERDICT_TEXT[v] || "", extra), detail)];
    if (claims[v]) card.push(certificateBlock(...claims[v]));
    return card;
  }
  const REDUNDANCY = { both: "never affects whether the rule matches",
                       true: "is implied by the rest of the condition: replacing it with true changes nothing",
                       false: "is covered by the rest of the condition: replacing it with false changes nothing" };
  function renderCheck(out, a) {
    const r = out.rule_satisfiable || {};
    const sat = r.status === "SAT", unsat = r.status === "UNSAT";
    const word = sat ? "Can fire" : unsat ? "Never fires" : "Undetermined";
    const text = sat ? "At least one event matches this rule. The example below was confirmed by the separate matcher."
      : unsat ? "Proved: no event can satisfy this rule’s condition. The rule is dead."
      : "Not decided: " + ((r.reasons || []).join("; ") || "no reason was reported") + ".";
    const extra = out.error ? [el("p", { class: "notice warn", text: out.error })] : [];
    const detail = el("div", { class: "report-detail" });
    if (r.witness) detail.append(el("div", { class: "direction" }, el("h3", { text: "An event that fires the rule" }), eventTable(r.witness),
      el("p", { class: "replay" }, el("span", {}, icon("yes"), "Confirmed by the separate matcher"))));
    const findings = [];
    for (const name of out.unsatisfiable_identifiers || []) findings.push(el("li", {}, el("code", { text: name }), " can never match any event."));
    for (const [name, how] of Object.entries(out.redundant_identifiers || {})) findings.push(el("li", {}, el("code", { text: name }), " " + (REDUNDANCY[how] || how) + "."));
    for (const [name, why] of Object.entries(out.undetermined_identifiers || {})) findings.push(el("li", {}, el("code", { text: name }), " was not decided: " + [].concat(why).join("; ") + "."));
    if (sat) {
      detail.append(el("div", { class: "direction" }, el("h3", { text: findings.length ? "Selections worth a look" : "Every selection matters" }),
        findings.length ? el("ul", { class: "findings" }, findings) : el("p", { text: "No selection is dead or redundant." }),
        out.redundancy_incomplete ? el("p", { text: "The redundancy search ran out of time for some selections; only proven findings are listed." }) : null));
    }
    if (unsat) detail.append(el("div", { class: "direction" }, el("h3", { text: "Why it never fires" }), el("p", { text: "The solver refuted the whole condition. Create a certificate below to have the separate checker confirm it." })));
    const card = [el("div", { class: "report-main" }, summary(word, sat ? "v-BROADENED" : unsat ? "v-NARROWED" : "v-UNDETERMINED", sat ? "FIRES" : unsat ? "NEVER" : "UNDETERMINED", text, extra), detail)];
    if (unsat) card.push(certificateBlock("unsat", [["rule.yml", a]], "no event matches the rule"));
    return card;
  }

  // ---- certificates -----------------------------------------------------------------------------
  function download(name, text, type) {
    const url = URL.createObjectURL(new Blob([text], { type: type || "application/octet-stream" }));
    const link = el("a", { href: url, download: name });
    document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }
  function certificateBlock(claim, rules, meaning) {
    const button = el("button", { class: "btn btn--secondary", type: "button", text: "Create a certificate" });
    const left = el("div", {}, el("h3", { text: "Certificate" }),
      el("p", {}, "Claim ", el("code", { text: claim }), ": " + meaning + ". A separate checker re-derives every step of the proof without calling the solver."), button);
    const right = el("div", { class: "cert-doc", hidden: true });
    const block = el("div", { class: "certificate" }, left, right);
    button.addEventListener("click", async () => {
      button.disabled = true;
      button.textContent = "Creating and checking…";
      try {
        const msg = await request({ type: "certify", claim, rules }, HARD_LIMIT_MS + 8000);
        const out = JSON.parse(msg.result);
        button.remove();
        right.hidden = false;
        if (!out.certified) {
          right.append(el("p", { class: "cert-seal bad" }, icon("no"), "No certificate"), el("p", { text: out.reason }));
          return;
        }
        right.append(el("p", { class: "cert-seal" + (out.verified ? "" : " bad") }, icon(out.verified ? "yes" : "no"),
          out.verified ? "Verified by the separate checker" : "Rejected by the checker: " + out.reason));
        const h = out.header || {};
        const rows = [["Claim", claim], ["Rule order", out.files.join(" then ")], ["Schema", h.schema || ""], ["Unicode", h.unicode_version || ""]];
        (h.rule_sha256 || []).forEach((d, i) => rows.push(["SHA-256 of " + out.files[i], d]));
        right.append(el("table", { class: "kv" }, el("tbody", {}, rows.map(([k, v]) => el("tr", {}, el("td", { text: k }), el("td", { text: v }))))));
        const actions = el("div", { class: "actions" });
        const dl = (label, name, text, type) => { const b = el("button", { class: "btn btn--secondary rp-btn-small", type: "button", text: label }); b.addEventListener("click", () => download(name, text, type)); return b; };
        actions.append(dl("Download certificate.json", "certificate.json", out.certificate + "\n", "application/json"));
        for (const [name, text] of rules) actions.append(dl("Download " + name, name, text, "application/yaml"));
        right.append(actions);
        right.append(el("pre", {}, el("code", { text: "ruleproof verify certificate.json " + out.files.join(" ") + " --claim " + claim })));
        right.append(el("p", { class: "cert-note", text: "The certificate records Unicode " + (h.unicode_version || "?") + ", the version of this browser runtime. A checker on a Python with a different Unicode database rejects it instead of guessing; Python 3.12 matches." }));
      } catch (err) {
        button.disabled = false;
        button.textContent = "Create a certificate";
        left.append(el("p", { class: "wb-status error", text: String(err.message || err) }));
      }
    });
    return block;
  }

  // ---- run -------------------------------------------------------------------------------------
  async function run() {
    const a = ui.a.value, b = ui.b.value;
    if (!a.trim() || (mode === "diff" && !b.trim())) {
      ui.status.textContent = mode === "diff" ? "Both versions need a rule. Paste one or pick an example." : "Paste a rule or pick an example.";
      ui.status.classList.add("error");
      return;
    }
    if (bytes(a) > MAX_BYTES || (mode === "diff" && bytes(b) > MAX_BYTES)) {
      ui.status.textContent = "Each rule must be at most 64 KiB.";
      ui.status.classList.add("error");
      return;
    }
    ui.run.disabled = true;
    ui.status.classList.remove("error");
    ui.status.replaceChildren(el("span", { class: "progress", "aria-hidden": "true" }, el("span")), engineInfo ? "Analysing" : "Loading the engine, then analysing");
    try {
      await boot();
      setEngine("busy", "Analysing");
      const t0 = performance.now();
      const msg = await request(mode === "diff" ? { type: "diff", a, b } : { type: "check", a }, HARD_LIMIT_MS);
      const out = JSON.parse(msg.result);
      const seconds = (performance.now() - t0) / 1000;
      const card = el("section", { class: "report-card", "aria-label": "Result" });
      card.append(...(mode === "diff" ? renderDiff(out, a, b) : renderCheck(out, a)));
      const m = engineInfo.manifest || {};
      const save = el("button", { type: "button", text: "Download the result as JSON" });
      save.addEventListener("click", () => download("ruleproof-" + mode + ".json", JSON.stringify(out, null, 1) + "\n", "application/json"));
      card.append(el("div", { class: "report-meta" },
        el("span", { text: "RuleProof " + engineInfo.version }), el("span", { text: "Python " + engineInfo.python + " on Pyodide " + (m.pyodide || "?") }),
        el("span", { text: "Unicode " + engineInfo.unicode }), el("span", { text: "Wheel SHA-256 " + String(m.sha256 || "").slice(0, 16) + "…, checked" }),
        el("span", { text: seconds.toFixed(2) + " s" }), save));
      ui.result.replaceChildren(card);
      requestAnimationFrame(() => card.classList.add("fresh"));
      ui.status.textContent = "";
      setEngine("ready", "RuleProof " + engineInfo.version + " ready");
    } catch (err) {
      ui.status.textContent = String(err.message || err);
      ui.status.classList.add("error");
      if (engineInfo) setEngine("ready", "RuleProof " + engineInfo.version + " ready");
    } finally {
      ui.run.disabled = false;
    }
  }

  // ---- wiring ----------------------------------------------------------------------------------
  document.querySelectorAll('input[name="mode"]').forEach((r) => r.addEventListener("change", () => setMode(r.value)));
  ui.example.addEventListener("change", () => loadExample(ui.example.value));
  for (const area of [ui.a, ui.b]) {
    area.addEventListener("input", refreshEditors);
    area.addEventListener("scroll", syncScroll);
    area.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); } });
  }
  ui.run.addEventListener("click", run);
  setEngine("", "Engine not loaded yet");

  fetch("assets/examples.json").then((r) => r.json()).then((list) => {
    examples = list;
    const wanted = examples.find((x) => "#" + x.key === location.hash);
    if (wanted) { setMode(wanted.mode, true); fillExamples(wanted.key); }
    else setMode("diff");
  }).catch(() => { ui.status.textContent = "The examples could not be loaded. Paste your own rules."; });

  const idle = window.requestIdleCallback || ((f) => setTimeout(f, 600));
  idle(() => boot().catch((err) => { ui.status.textContent = String(err.message || err); ui.status.classList.add("error"); }));
})();
