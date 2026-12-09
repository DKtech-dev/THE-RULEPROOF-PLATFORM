// Browser checks of the built or deployed site (not run in CI: needs Chrome and Playwright).
//     npm i playwright-core   # once
//     CHROME=/usr/bin/google-chrome node site/tests/browser_checks.mjs http://127.0.0.1:8000/THE-RULEPROOF-PLATFORM/
// Runs every playground example and certificate, then the security checks: rule text and example
// events are rendered as text, the 64 KiB cap, the 12-second hard stop and restart (with a worker
// that never answers), and no request to any other origin.
import { chromium } from "playwright-core";
const base = process.argv[2] || "http://127.0.0.1:8765/THE-RULEPROOF-PLATFORM/";
const b = await chromium.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome", args: ["--no-sandbox"] });
const results = [];
// 0. every example, with certificates where offered
{
  const p = await (await b.newContext()).newPage();
  await p.goto(base + "playground.html"); await p.waitForSelector("#engine.ready", { timeout: 90000 });
  const expect = { narrowed: "Narrowed", equivalent: "Equivalent", broadened: "Broadened", changed: "Changed", scope: "Undetermined",
                   dead: "Never fires", swallowed: "Never fires", inert: "Can fire", healthy: "Can fire" };
  for (const mode of ["diff", "check"]) {
    await p.click(`label[for=mode-${mode}]`);
    for (const key of await p.$$eval("#example option", (o) => o.map((x) => x.value))) {
      await p.selectOption("#example", key); await p.click("#run");
      await p.waitForSelector("#result .report-card, #status.error", { timeout: 30000 });
      const verdict = await p.textContent("#result .verdict").catch(() => "error");
      let cert = "";
      const button = await p.$("#result .certificate button");
      if (button) { await button.click(); await p.waitForSelector("#result .cert-seal", { timeout: 30000 }); cert = (await p.textContent("#result .cert-seal")).trim(); }
      results.push(`${verdict === expect[key] && !cert.startsWith("Rejected") ? "ok  " : "FAIL"} ${mode} ${key}: ${verdict}${cert ? " | " + cert : ""}`);
    }
  }
  await p.context().close();
}
// 1. injection: hostile title, field names and values; witness echoes them back
{
  const p = await (await b.newContext()).newPage();
  let dialogs = 0; p.on("dialog", (d) => { dialogs++; d.dismiss(); });
  await p.goto(base + "playground.html"); await p.waitForSelector("#engine.ready", { timeout: 90000 });
  const evil = `title: "<img src=x onerror=alert(1)><script>alert(2)</script>"
logsource: {product: windows, category: process_creation}
detection:
  sel:
    "<svg onload=alert(3)>|contains": "<img src=y onerror=alert(4)>"
  condition: sel
`;
  await p.fill("#rule-a", evil); await p.fill("#rule-b", evil.replace("alert(4)>", "alert(4)>x"));
  await p.click("#run"); await p.waitForSelector("#result .report-card, #status.error", { timeout: 30000 });
  await p.waitForTimeout(1000);
  const injected = await p.evaluate(() => [...document.querySelectorAll("#result *")].filter((n) => /^(img|script|iframe|object)$/i.test(n.tagName) || [...n.attributes].some((a) => /^on/i.test(a.name))).length);
  const shown = await p.evaluate(() => document.querySelector("#result").textContent.includes("<img src=y onerror=alert(4)>"));
  results.push(`injection: verdict=${await p.textContent("#result .verdict").catch(() => "none")} injected-elements=${injected} dialogs=${dialogs} hostile-text-shown-as-text=${shown}`);
  // 2. size cap
  await p.fill("#rule-a", "x: " + "a".repeat(70 * 1024));
  await p.click("#run"); await p.waitForTimeout(300);
  results.push(`size cap: status="${await p.textContent("#status")}" counter="${await p.textContent("#count-a")}"`);
  await p.context().close();
}
// 3. hard stop: a worker that loads but never answers an analysis
{
  const ctx = await b.newContext();
  let served = 0;
  await ctx.route("**/assets/engine-worker.js*", (route) => { served++; route.fulfill({ contentType: "text/javascript",
    body: `self.onmessage = (e) => { if (e.data.type === "init") self.postMessage({ id: e.data.id, ok: true, info: { version: "stub", python: "-", unicode: "-" }, manifest: {} }); };` }); });
  const p = await ctx.newPage();
  await p.goto(base + "playground.html"); await p.waitForSelector("#engine.ready", { timeout: 30000 });
  for (let i = 0; i < 50 && !(await p.inputValue("#rule-b")); i++) await p.waitForTimeout(100);   // examples loaded
  const t0 = Date.now(); await p.click("#run");
  await p.waitForSelector("#status.error", { timeout: 20000 });
  results.push(`hard stop: after ${((Date.now() - t0) / 1000).toFixed(1)} s status="${await p.textContent("#status")}"`);
  await p.waitForSelector("#engine.ready", { timeout: 20000 });
  results.push(`restart: worker script fetched ${served} times; pill="${await p.textContent("#engine-state")}"; run button enabled=${await p.isEnabled("#run")}`);
  await ctx.close();
}
// 4. third-party requests: none
{
  const p = await (await b.newContext()).newPage();
  const foreign = new Set(); p.on("request", (r) => { const u = new URL(r.url()); if (!r.url().startsWith(base) && u.protocol.startsWith("http")) foreign.add(u.host); });
  for (const path of ["", "playground.html", "evidence.html", "research.html"]) { await p.goto(base + path, { waitUntil: "networkidle" }); }
  await p.waitForTimeout(4000);
  results.push(`foreign hosts contacted: ${[...foreign].join(", ") || "none"}`);
}
console.log(results.join("\n"));
await b.close();
