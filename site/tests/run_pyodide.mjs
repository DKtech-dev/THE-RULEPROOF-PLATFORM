// Run RuleProof's diff on exported pairs inside Pyodide (Node), with the same 5-second budget as
// the native confirmatory run. Usage: node run_pyodide.mjs PYODIDE_DIR WHEEL PAIRS.json OUT.json
import { loadPyodide } from "pyodide";
import { readFileSync, writeFileSync } from "fs";
const [pyodideDir, wheel, pairsPath, outPath] = process.argv.slice(2);
const py = await loadPyodide({ indexURL: pyodideDir });
await py.loadPackage("pyyaml");
py.FS.writeFile("/tmp/ruleproof.whl", readFileSync(wheel));
py.runPython(`
import sys, zipfile
zipfile.ZipFile("/tmp/ruleproof.whl").extractall("/tmp/site")
sys.path.insert(0, "/tmp/site")
`);
const run = py.runPython(`
import json, time
from ruleproof import analyses, clear_caches
from ruleproof.sigma import compile_rule, load_yaml_docs
def run(old, new):
    clear_caches()
    t0 = time.monotonic()
    a, b = compile_rule(load_yaml_docs(old)[0], "old.yml"), compile_rule(load_yaml_docs(new)[0], "new.yml")
    out = analyses.diff(a, b, {"deadline": time.monotonic() + 5.0})
    seconds = time.monotonic() - t0
    w = {k: out[k].get("witness") for k in ("lost_detections", "new_matches")}
    reasons = [r for k in ("lost_detections", "new_matches") for r in out[k].get("reasons", [])]
    return json.dumps({"verdict": out["verdict"], "witness": w, "reasons": reasons[:2], "seconds": round(seconds, 3)})
run
`);
const pairs = JSON.parse(readFileSync(pairsPath, "utf8"));
const results = [];
const t0 = Date.now();
for (const item of pairs.items) {
  let r;
  try { r = JSON.parse(run(item.old, item.new)); } catch (e) { r = { verdict: "ERROR", error: String(e).slice(0, 200) }; }
  results.push({ id: item.id, ...r });
}
const env = py.runPython("import sys, unicodedata; f'{sys.version.split()[0]} unicode {unicodedata.unidata_version}'");
writeFileSync(outPath, JSON.stringify({ runtime: `pyodide ${py.version}, python ${env}`, seconds: (Date.now() - t0) / 1000, results }));
console.log(`${results.length} pairs in ${(Date.now() - t0) / 1000} s`);
