// Home page: the example list in the app frame, and live editing of the open edit. Every verdict on
// the page is static HTML computed by the release engine at build time; this script only switches
// which one shows, and on request loads the same engine in the browser to recompute an edit.
"use strict";
(function () {
  const app = document.querySelector(".rp-app");
  if (!app) return;
  const buttons = [...app.querySelectorAll("[data-open]")];
  const panes = new Map([...app.querySelectorAll(".rp-open")].map((p) => [p.dataset.key, p]));
  const live = app.querySelector("[data-live]");
  const status = app.querySelector("[data-live-status]");
  const start = app.querySelector("[data-live-start]");
  let editing = null, sessions = 0;

  function show(key, focus) {
    stopEditing();
    buttons.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.open === key)));
    panes.forEach((p, k) => { p.hidden = k !== key; });
    const pane = panes.get(key);
    live.hidden = !pane || pane.dataset.mode !== "diff";
    if (focus) { const b = buttons.find((x) => x.dataset.open === key); b.focus(); b.scrollIntoView({ block: "nearest", inline: "nearest" }); }
  }
  buttons.forEach((b, i) => {
    b.addEventListener("click", () => show(b.dataset.open));
    b.addEventListener("keydown", (e) => {
      const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
      if (!step) return;
      e.preventDefault();
      show(buttons[(i + step + buttons.length) % buttons.length].dataset.open, true);
    });
  });

  // ---- live editing with the engine running in this browser ------------------------------------
  let worker = null, ready = null, seq = 0, timer = null;
  const waiters = new Map();
  function ask(msg) {
    return new Promise((resolve, reject) => { const id = ++seq; waiters.set(id, { resolve, reject }); worker.postMessage(Object.assign({ id }, msg)); });
  }
  function engine() {
    if (ready) return ready;
    worker = new Worker(document.querySelector('script[src*="home.js"]').src.replace(/home\.js.*$/, "engine-worker.js"));
    worker.onmessage = (e) => { const w = waiters.get(e.data.id); if (w) { waiters.delete(e.data.id); e.data.ok ? w.resolve(e.data) : w.reject(new Error(e.data.error)); } };
    worker.onerror = (e) => { e.preventDefault(); reset("The engine stopped."); };
    ready = ask({ type: "init" });
    ready.catch(() => reset());           // a failed start can be retried with the next edit
    return ready;
  }
  function reset(message) {
    for (const w of waiters.values()) w.reject(new Error(message || "The engine stopped."));
    waiters.clear();
    if (worker) worker.terminate();
    worker = null; ready = null;
  }
  function say(text, error) { status.textContent = text; status.classList.toggle("error", !!error); }
  function stopEditing() {
    if (!editing) return;
    editing.areas.forEach((area, i) => area.replaceWith(editing.pres[i]));
    editing.result.replaceWith(editing.original);
    editing = null;
    start.textContent = "Edit these rules";
    say("Edit the rules and the engine in your browser recomputes the verdict.");
  }
  function startEditing() {
    const pane = [...panes.values()].find((p) => !p.hidden);
    const pres = [...pane.querySelectorAll("pre.yaml")];
    const areas = pres.map((pre) => {
      const area = document.createElement("textarea");
      area.className = "bench-editor";
      area.spellcheck = false;
      area.setAttribute("autocapitalize", "off");
      area.setAttribute("aria-label", pre.dataset.side === "old" ? "Rule before the edit" : "Rule after the edit");
      area.value = [...pre.querySelectorAll(".ln")].map((l) => l.textContent.replace(/^ $/, "")).join("\n") + "\n";
      pre.replaceWith(area);
      area.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(recompute, 450); });
      return area;
    });
    const original = pane.querySelector(".rp-open__result");
    const result = original.cloneNode(true);
    original.replaceWith(result);
    editing = { pane, pres, areas, original, result, session: ++sessions };
    start.textContent = "Restore the example";
    say("Loading the engine in your browser, about 14 MB once…");
    engine().then(() => { say("Engine ready. Edit either rule."); recompute(); }, (err) => say(String(err.message || err), true));
    areas[areas.length - 1].focus();
  }
  const LINE = {
    EQUIVALENT: "Both versions match exactly the same events. Refuted in both directions.",
    BROADENED: "The new version matches every event the old one did, and more. Nothing was lost.",
    NARROWED: "The new version matches only events the old one matched, and not all of them.",
    CHANGED: "Each version matches events the other does not: detections lost and matches added.",
    UNDETERMINED: "At least one direction was not decided. RuleProof reports why instead of guessing.",
  };
  async function recompute() {
    if (!editing || editing.areas.length < 2) return;
    const [a, b] = editing.areas.map((x) => x.value);
    const session = editing.session;
    say("Analysing…");
    try {
      const info = (await engine()).info;
      const t0 = performance.now();
      const msg = await ask({ type: "diff", a, b });
      if (!editing || editing.session !== session) return;   // an answer for an edit no longer open
      paint(editing.result, JSON.parse(msg.result));
      say("Recomputed in your browser in " + ((performance.now() - t0) / 1000).toFixed(2) + " s by RuleProof " + info.version + ".");
    } catch (err) {
      say(String(err.message || err).split("\n").pop(), true);
    }
  }
  function paint(box, out) {
    const v = out.verdict;
    const verdict = box.querySelector(".rp-verdict");
    verdict.className = "rp-verdict v-" + v;
    verdict.textContent = v.charAt(0) + v.slice(1).toLowerCase();
    box.querySelector(".rp-line").textContent = LINE[v] || "";
    const holder = document.createElement("div");
    holder.innerHTML = window.RuleProofRelation ? window.RuleProofRelation.markup(v) : "";
    const old = box.querySelector(".relation");
    if (old && holder.firstChild) old.replaceWith(holder.firstChild);
    box.querySelectorAll(".witness").forEach((w) => w.remove());
    const foot = box.querySelector(".spec-foot");
    for (const [key, name] of [["lost_detections", "Lost detection, replayed by the separate matcher"], ["new_matches", "New match, replayed by the separate matcher"]]) {
      const r = out[key] || {};
      if (!r.witness) continue;
      const w = document.createElement("div"); w.className = "witness";
      const t = document.createElement("p"); t.className = "witness-title"; t.textContent = name;
      const table = document.createElement("table"); table.className = "kv";
      const body = document.createElement("tbody");
      for (const k of Object.keys(r.witness).sort()) {
        const tr = document.createElement("tr");
        const c1 = document.createElement("td"); c1.textContent = k;
        const c2 = document.createElement("td"); c2.textContent = JSON.stringify(r.witness[k]);
        tr.append(c1, c2); body.append(tr);
      }
      table.append(body); w.append(t, table); box.insertBefore(w, foot);
    }
    if (v === "UNDETERMINED") {
      const reasons = [].concat((out.lost_detections || {}).reasons || [], (out.new_matches || {}).reasons || []);
      const w = document.createElement("div"); w.className = "witness";
      const t = document.createElement("p"); t.className = "witness-title";
      t.textContent = out.logsource_change ? "The log source changed, so the scopes need a field mapping to compare." : "Why: " + (reasons.join("; ") || "no reason reported");
      w.append(t); box.insertBefore(w, foot);
    }
    const note = foot.querySelector("span");
    if (note) note.textContent = "Recomputed live. Certificates are made in the playground.";
  }
  start.addEventListener("click", () => (editing ? stopEditing() : startEditing()));
  show(buttons[0].dataset.open);
})();
