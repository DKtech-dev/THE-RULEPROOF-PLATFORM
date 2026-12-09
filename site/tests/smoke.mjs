// Smoke test of the built site's engine: loads the vendored Pyodide and the engine wheel exactly as
// the browser worker does (checksum first), then runs two playground examples.
//     node site/tests/smoke.mjs site/_site
import { loadPyodide } from "pyodide";
import { readFileSync } from "fs";
import { createHash } from "crypto";
import { join, resolve } from "path";

const site = resolve(process.argv[2] || "site/_site");
const manifest = JSON.parse(readFileSync(join(site, "engine/engine.json"), "utf8"));
const wheel = readFileSync(join(site, "engine", manifest.wheel));
const digest = createHash("sha256").update(wheel).digest("hex");
if (digest !== manifest.sha256) throw new Error(`wheel checksum ${digest} != ${manifest.sha256}`);
const py = await loadPyodide({ indexURL: join(site, "pyodide") + "/" });
if (py.version !== manifest.pyodide) throw new Error(`Pyodide ${py.version} != ${manifest.pyodide}`);
await py.loadPackage("pyyaml", { messageCallback: () => {} });
py.FS.writeFile("/tmp/ruleproof.whl", wheel);
const run = py.runPython(`
import json, sys, zipfile
zipfile.ZipFile("/tmp/ruleproof.whl").extractall("/tmp/engine")
sys.path.insert(0, "/tmp/engine")
from ruleproof import __version__, analyses
from ruleproof.sigma import compile_rule, load_yaml_docs
def run(kind, a, b):
    ra = compile_rule(load_yaml_docs(a)[0], "a.yml")
    if kind == "check":
        return analyses.check(ra)["rule_satisfiable"]["status"]
    return analyses.diff(ra, compile_rule(load_yaml_docs(b)[0], "b.yml"))["verdict"]
run
`);
const examples = JSON.parse(readFileSync(join(site, "assets/examples.json"), "utf8"));
const expect = { narrowed: "NARROWED", equivalent: "EQUIVALENT", broadened: "BROADENED", changed: "CHANGED", scope: "UNDETERMINED", dead: "UNSAT", swallowed: "UNSAT", inert: "SAT", healthy: "SAT" };
let failed = 0;
for (const x of examples) {
  const got = run(x.mode, x.a, x.b ?? null);
  const ok = got === expect[x.key];
  if (!ok) failed++;
  console.log(`${ok ? "ok  " : "FAIL"} ${x.mode} ${x.key}: ${got}`);
}
console.log(`RuleProof ${py.runPython("__version__")} on Pyodide ${py.version}, wheel ${digest.slice(0, 12)}`);
process.exit(failed ? 1 : 0);
