// Renders docs/assets/social-preview.svg to social-preview.png at 1280x640.
import { chromium } from "playwright-core";
import { readFileSync } from "fs";
const [src, out] = process.argv.slice(2);
const b = await chromium.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome", args: ["--no-sandbox"] });
const p = await (await b.newContext({ viewport: { width: 1280, height: 640 }, deviceScaleFactor: 1 })).newPage();
await p.setContent(`<body style="margin:0"><img src="data:image/svg+xml;base64,${readFileSync(src).toString("base64")}" width="1280" height="640">`);
await p.waitForTimeout(300);
await p.screenshot({ path: out, clip: { x: 0, y: 0, width: 1280, height: 640 } });
await b.close();
