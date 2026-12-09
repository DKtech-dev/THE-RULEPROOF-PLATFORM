// RuleProof engine worker. Runs the real RuleProof wheel on Pyodide (CPython on WebAssembly).
// Everything is loaded from this site's own origin; the wheel is checked against the SHA-256 in
// engine/engine.json before it is installed. Results go back as JSON strings; the page renders
// them as text, never as HTML.
"use strict";
importScripts("../pyodide/pyodide.js");

const MAX_RULE_BYTES = 64 * 1024;
let ready = null;

function hex(buffer) {
  return Array.from(new Uint8Array(buffer), (b) => b.toString(16).padStart(2, "0")).join("");
}

async function boot() {
  const manifest = await (await fetch("../engine/engine.json", { cache: "no-cache" })).json();
  const py = await loadPyodide({ indexURL: new URL("../pyodide/", self.location).href });
  await py.loadPackage("pyyaml", { messageCallback: () => {} });
  const wheel = await (await fetch("../engine/" + manifest.wheel)).arrayBuffer();
  const digest = hex(await crypto.subtle.digest("SHA-256", wheel));
  if (digest !== manifest.sha256) {
    throw new Error("engine wheel checksum mismatch: expected " + manifest.sha256 + ", got " + digest);
  }
  py.FS.writeFile("/tmp/ruleproof.whl", new Uint8Array(wheel));
  py.runPython(`
import sys, zipfile
zipfile.ZipFile("/tmp/ruleproof.whl").extractall("/tmp/engine")
sys.path.insert(0, "/tmp/engine")
`);
  const api = py.runPython(`
import json, os, sys, time, tempfile, unicodedata
from ruleproof import __version__, analyses, certificate, clear_caches
from ruleproof.sigma import compile_rule, load_yaml_docs, expand_collection

BUDGET_SECONDS = 5.0   # the budget of the native confirmatory runs and the equivalence test
CHECK_SECONDS = 1.5

def _rule(text, name):
    docs = [d for d in load_yaml_docs(text) if d is not None]
    docs = expand_collection(docs)
    if len(docs) != 1:
        raise ValueError(f"{name}: expected one rule document, found {len(docs)}")
    return compile_rule(docs[0], name)

def _deadline(seconds=BUDGET_SECONDS):
    return {"deadline": time.monotonic() + seconds}

def info():
    return json.dumps({"version": __version__, "python": sys.version.split()[0],
                       "unicode": unicodedata.unidata_version})

def run_diff(a, b):
    clear_caches()
    t0 = time.monotonic()
    ra, rb = _rule(a, "old.yml"), _rule(b, "new.yml")
    out = analyses.diff(ra, rb, _deadline())
    out["fires"] = {"old": analyses.check(ra, _deadline(CHECK_SECONDS))["rule_satisfiable"]["status"],
                    "new": analyses.check(rb, _deadline(CHECK_SECONDS))["rule_satisfiable"]["status"]}
    out["errors"] = [ra.error, rb.error]
    out["seconds"] = round(time.monotonic() - t0, 3)
    return json.dumps(out, default=str)

def run_check(a):
    clear_caches()
    t0 = time.monotonic()
    ra = _rule(a, "rule.yml")
    out = analyses.check(ra, _deadline())
    out["seconds"] = round(time.monotonic() - t0, 3)
    return json.dumps(out, default=str)

def run_certify(rules_json, claim):
    """rules_json: [[file name, text], ...] in claim order. Certify, then verify with the
    separate checker, exactly as the certify and verify commands do."""
    clear_caches()
    rules = json.loads(rules_json)
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for name, text in rules:
            p = os.path.join(tmp, name)
            with open(p, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            paths.append(p)
        try:
            payload = certificate.serialize(certificate.certify(paths, claim))
        except (certificate.CertificateError, RecursionError) as e:
            return json.dumps({"certified": False, "reason": str(e)})
        try:
            header = certificate.verify(json.loads(payload), paths, claim=claim, max_seconds=10.0)
            verified, reason = True, None
        except (certificate.CertificateError, RecursionError) as e:
            header, verified, reason = None, False, str(e)
        return json.dumps({"certified": True, "verified": verified, "reason": reason,
                           "certificate": payload, "header": header, "claim": claim,
                           "files": [name for name, _ in rules]}, default=str)

{"info": info, "diff": run_diff, "check": run_check, "certify": run_certify}
`);
  return { py, api, manifest, info: JSON.parse(api.get("info")()) };
}

function tooLarge(text) {
  return new TextEncoder().encode(text || "").length > MAX_RULE_BYTES;
}

self.onmessage = async (event) => {
  const msg = event.data || {};
  try {
    if (!ready) ready = boot();
    const engine = await ready;
    if (msg.type === "init") {
      self.postMessage({ id: msg.id, ok: true, info: engine.info, manifest: engine.manifest });
      return;
    }
    const texts = msg.type === "certify" ? (msg.rules || []).map((r) => r[1]) : [msg.a, msg.b];
    if (texts.some(tooLarge)) throw new Error("a rule is larger than 64 KiB");
    let out;
    if (msg.type === "diff") out = engine.api.get("diff")(msg.a, msg.b);
    else if (msg.type === "check") out = engine.api.get("check")(msg.a);
    else if (msg.type === "certify") out = engine.api.get("certify")(JSON.stringify(msg.rules), msg.claim);
    else throw new Error("unknown request");
    self.postMessage({ id: msg.id, ok: true, result: out });
  } catch (err) {
    const text = String(err && err.message ? err.message : err);
    self.postMessage({ id: msg.id, ok: false, error: text.split("\n").slice(-3).join(" ").slice(0, 600) });
  }
};
