// Browser checks of the home page (not run in CI: needs Chrome and Playwright): every example in the
// app frame shows its own build-time verdict, arrow keys move the selection, and live editing loads
// the engine in the browser and recomputes. CSP is bypassed only so the test can poll the page.
//     CHROME=/usr/bin/google-chrome node site/tests/home_checks.mjs http://127.0.0.1:8000/THE-RULEPROOF-PLATFORM/
import { chromium } from "playwright-core";
const base = process.argv[2] || "http://127.0.0.1:8765/THE-RULEPROOF-PLATFORM/";
const b = await chromium.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome", args: ["--no-sandbox"] });
const p = await (await b.newContext({ viewport: { width: 1440, height: 900 }, bypassCSP: true })).newPage();
const errs = []; p.on("pageerror", (e) => errs.push(e.message));
await p.goto(base, { waitUntil: "networkidle" });
const out = [];
// switching examples
for (const key of await p.$$eval("[data-open]", (b) => b.map((x) => x.dataset.open))) {
  await p.click(`[data-open="${key}"]`);
  const shown = await p.$$eval(".rp-open", (ps) => ps.filter((x) => !x.hidden).map((x) => x.dataset.key));
  const v = await p.textContent(`#open-${key} .rp-verdict`);
  out.push(`${shown.length === 1 && shown[0] === key ? "ok  " : "FAIL"} show ${key}: ${v.trim()}`);
}
// keyboard
await p.focus('[data-open]'); await p.keyboard.press("ArrowDown");
out.push(`${await p.evaluate(() => document.activeElement.getAttribute("aria-pressed")) === "true" ? "ok  " : "FAIL"} arrow key moves and selects`);
// live editing of the first edit
await p.click('[data-open]');
await p.click("[data-live-start]");
await p.waitForFunction(() => /Recomputed/.test(document.querySelector("[data-live-status]").textContent), null, { timeout: 120000 });
const before = await p.textContent(".rp-open:not([hidden]) .rp-verdict");
const areas = await p.$$(".rp-open:not([hidden]) textarea");
const oldText = await areas[0].inputValue();
await areas[1].fill(oldText);   // make the new version identical to the old one
await p.waitForFunction(() => /Equivalent/.test(document.querySelector(".rp-open:not([hidden]) .rp-verdict").textContent), null, { timeout: 60000 });
out.push(`ok   live: ${before.trim()} -> Equivalent after copying the old rule; ${await p.textContent("[data-live-status]")}`);
await p.click("[data-live-start]");
out.push(`${(await p.textContent(".rp-open:not([hidden]) .rp-verdict")).trim() === before.trim() ? "ok  " : "FAIL"} restore puts the build-time verdict back`);
out.push(errs.length ? "FAIL page errors: " + errs.join("; ") : "ok   no page errors");
console.log(out.join("\n"));
await b.close();
