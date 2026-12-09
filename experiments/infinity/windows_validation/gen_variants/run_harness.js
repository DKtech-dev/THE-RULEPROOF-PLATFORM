#!/usr/bin/env node
/*
 * Headless ArgFuscator variant generator for RuleProof INFINITY Windows validation.
 *
 * WHAT IT DOES
 *   Loads ArgFuscator's own TypeScript (compiled to an ES5 bundle by build_bundle.sh)
 *   inside a Node `vm` sandbox with a minimal DOM shim, and runs the REAL modifier
 *   code (the GenerateOutput() methods and their constructors) on the harmless
 *   commands in ../harmless_commands.json, using each tool's real profile modifier
 *   settings from the ArgFuscator models directory.
 *
 *   It does NOT touch the models' own example commands (many are attack commands):
 *   it reads only each model's `modifiers` settings and `arguments` vocabulary.
 *
 * DETERMINISM
 *   ArgFuscator's modifiers call Math.random (via Modifier.CoinFlip / ChooseRandom /
 *   Shuffle / RandomString). We replace Math.random in the sandbox with a seeded
 *   mulberry32 PRNG. Each emitted variant uses a fresh, documented seed:
 *       seed = fnv1a32(tool + "|" + scenario + "|" + variantIndex)
 *   so the whole corpus is reproducible from this script alone.
 *
 *   NOTE ON FIDELITY: the ArgFuscator UI retries obfuscation up to 10x until the
 *   output differs from the input. We do NOT retry: each seed yields exactly one
 *   deterministic pass, and variants that happen to equal the original are kept and
 *   flagged (changed=false). This is intentional (reproducibility + it surfaces how
 *   often a single-modifier pass is a no-op).
 *
 * OUTPUT
 *   variants.jsonl  (one JSON object per line) and counts.json in this directory.
 *
 * USAGE
 *   node run_harness.js --bundle <bundle.js> --models <modelsDir> \
 *        --harmless <harmless_commands.json> --out <dir> [--n 20] [--seed-salt 0]
 */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

function arg(name, def) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 && i + 1 < process.argv.length ? process.argv[i + 1] : def;
}
const BUNDLE   = arg('bundle', path.join(__dirname, 'argfuscator_bundle.js'));
const MODELS   = arg('models');
const HARMLESS = arg('harmless', path.join(__dirname, '..', 'harmless_commands.json'));
const OUTDIR   = arg('out', __dirname);
const N        = parseInt(arg('n', '20'), 10);
const SALT     = arg('seed-salt', '0');

if (!MODELS) { console.error('--models <dir> is required'); process.exit(2); }

// ---- seeded PRNG ---------------------------------------------------------
function fnv1a32(str) {
  let h = 0x811c9dc5 >>> 0;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h >>> 0;
}
function mulberry32(a) {
  return function () {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
let _rand = Math.random; // replaced per variant

// ---- minimal DOM shim ----------------------------------------------------
// The compiled bundle contains ArgFuscator's whole front-end. We never run the
// UI (OnLoad never fires), but class constructors (Token) and a couple of error
// helpers touch `document`/`window` at runtime, so we provide benign fakes.
// Token types the UI would read from the <menu> of token types:
const TOKEN_TYPES = ['command', 'argument', 'value', 'path', 'url', 'disabled', 'dummy'];
function makeEl(children) {
  const el = {
    _children: children || [],
    dataset: {}, style: {}, innerText: '', textContent: '', innerHTML: '', className: '',
    get children() { return this._children; },
    classList: { add() {}, remove() {}, contains() { return false; }, toggle() {} },
    appendChild(c) { this._children.push(c); return c; },
    insertBefore(c) { this._children.push(c); return c; },
    removeChild() {}, setAttribute() {}, getAttribute() { return null; },
    addEventListener() {}, removeEventListener() {}, dispatchEvent() { return true; },
    cloneNode() { return makeEl([]); },
    querySelector() { return makeEl([]); },
    querySelectorAll() { return makeNodeList([]); },
    getBoundingClientRect() { return { top: 0, left: 0, width: 0, height: 0 }; },
    contains() { return false; },
    get parentElement() { return makeEl([]); },
    get parentNode() { return makeEl([]); },
    get nextSibling() { return null; },
  };
  return el;
}
function makeNodeList(arr) { const nl = arr.slice(); nl.forEach = Array.prototype.forEach.bind(nl); return nl; }
function tokenTypeMenu() {
  return makeEl(TOKEN_TYPES.map(t => { const li = makeEl([]); li.dataset = { type: t }; li.innerText = t; return li; }));
}
const documentShim = {
  addEventListener() {},               // DOMContentLoaded handler registration (no-op)
  removeEventListener() {},
  getElementById(id) { return id === 'input-command' ? null : makeEl([]); },
  querySelector(sel) { return (sel === 'menu' || (typeof sel === 'string' && sel.indexOf('menu') === 0)) ? tokenTypeMenu() : makeEl([]); },
  querySelectorAll() { return makeNodeList([]); },
  createElement() { return makeEl([]); },
  createTextNode() { return makeEl([]); },
  body: makeEl([]),
};

// ---- build sandbox and load the bundle ----------------------------------
const sandbox = {
  console, JSON, Math: Object.assign(Object.create(Math), { random: () => _rand() }),
  RegExp, Array, Object, String, Number, Boolean, Date, Error, parseInt, parseFloat, isNaN,
  Map, Set, Symbol, Promise, encodeURIComponent, decodeURIComponent,
  document: documentShim,
  confirm: () => true, alert: () => {}, fetch: () => Promise.resolve(null),
  btoa: (s) => Buffer.from(s, 'binary').toString('base64'),
  atob: (s) => Buffer.from(s, 'base64').toString('binary'),
  setTimeout: () => 0, clearTimeout: () => {}, FileReader: function () {},
  Event: function () {}, HTMLElement: function () {}, Node: function () {},
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

let code = fs.readFileSync(BUNDLE, 'utf8');
// tsc emits a leading "use strict"; the ArgFuscator source has a top-level arrow
// parameter literally named `arguments` (ArgumentsToTextarea), which is a strict-mode
// SyntaxError. We run the bundle in sloppy mode so (a) it parses and (b) top-level
// var/function/class declarations attach to the vm context's global object, letting
// us read Modifier/Token/Argument back out.
code = code.replace(/^\s*["']use strict["'];?\s*/, '');
vm.runInContext(code, sandbox, { filename: 'argfuscator_bundle.js' });

const Modifier = sandbox.Modifier, Token = sandbox.Token, Argument = sandbox.Argument;
if (!Modifier || !Token) { console.error('bundle did not expose Modifier/Token'); process.exit(3); }
// Resolve the modifier implementation classes registered by the @Register decorators,
// keyed by JSON model name.
const IMPL = Modifier.GetAllModifiers();   // { ClassName: {Function, ...} }
function modifierClass(name) { return IMPL[name] ? IMPL[name].Function : sandbox[name]; }

// Constructor extra-argument builders, in positional order AFTER
// (InputCommand, IncludedTypes, Arguments, Probability). Derived from the
// TypeScript constructor signatures.
const asStr = (v) => Array.isArray(v) ? v.join('') : (v == null ? '' : String(v));
const asBool = (v) => v === true;
const EXTRA = {
  CharacterInsertion:    (s) => [asStr(s.Characters), ('Offset' in s ? Number(s.Offset) : undefined)],
  FilePathTransformer:   (s) => [asBool(s.PathTraversal), asBool(s.SubstituteSlashes), asBool(s.ExtraSlashes), asBool(s.ValidFilePaths)],
  OptionCharSubstitution:(s) => [asStr(s.OutputOptionChars)],
  QuoteInsertion:        ()  => [],
  RandomCase:            ()  => [],
  Regex:                 (s) => [asStr(s.RegexMatch), asStr(s.RegexReplace), asBool(s.CaseSensitive)],
  ReorderArgs:           (s) => [asBool(s.CombineShortForm), asBool(s.RandomiseOrder), asBool(s.SwapLongShortForm), asBool(s.InsertRedundantShortforms)],
  Sed:                   (s) => [asStr(s.SedStatements)],
  Shorthands:            (s) => [asBool(s.CaseSensitive)],
  UrlTransformer:        (s) => [asBool(s.LeaveOutProtocol), asBool(s.LeaveOutDoubleSlashes), asBool(s.SubstituteSlashes), asBool(s.IpToHex), asBool(s.PathTraversal)],
};

// Build Argument[] from a profile's `arguments` list (known-argument vocabulary).
function buildArguments(profArgs) {
  return (profArgs || []).map(a => new Argument(a.Arguments, a.ValueCount || 0, a.Redundant || false));
}

// Build fresh Token[] from a harmless command's typed token list.
function buildTokens(cmd) {
  return cmd.command.map(t => {
    const tok = new Token(Array.from(t.text), !!t.hasValue);
    tok.SetType(t.type);
    return tok;
  });
}

// Reconstruct the output command line exactly as ArgFuscator's UI renders it:
// space between tokens, EXCEPT no space is appended after a token whose last
// char is a ValueChar ('=' or ':').  (code.ts UpdateUITokens)
const VALUE_CHARS = ['=', ':'];
function render(tokens) {
  let out = '';
  for (let i = 0; i < tokens.length; i++) {
    const s = tokens[i].GetStringContent();
    out += s;
    const last = s.length ? s[s.length - 1] : '';
    if (i < tokens.length - 1 && VALUE_CHARS.indexOf(last) < 0) out += ' ';
  }
  return out;
}

// Apply one modifier (by model name) in place to the token array.
function applyModifier(name, settings, tokens, argObjs) {
  const Cls = modifierClass(name);
  if (!Cls) throw new Error('no class for modifier ' + name);
  const includedTypes = settings.AppliesTo || IMPL[name].DefaultIncludedTypes || [];
  const prob = (settings.Probability != null) ? String(settings.Probability) : '0.5';
  const extra = (EXTRA[name] || (() => []))(settings);
  const inst = new Cls(tokens, includedTypes, argObjs, prob, ...extra);
  inst.GenerateOutput();
}

// ---- main ----------------------------------------------------------------
const harmless = JSON.parse(fs.readFileSync(HARMLESS, 'utf8'));
const outPath = path.join(OUTDIR, 'variants.jsonl');
const ws = fs.createWriteStream(outPath, { encoding: 'utf8' });
const counts = {};
let total = 0;

for (const cmd of harmless.commands) {
  const tool = cmd.tool;
  const mp = path.join(MODELS, cmd.model);
  if (!fs.existsSync(mp)) { console.error('missing model', mp); continue; }
  const model = JSON.parse(fs.readFileSync(mp, 'utf8'));
  const ps = model.profiles;
  const prof = ps.find(p => p.platform === 'windows') || ps[0];
  const mods = prof.parameters.modifiers;              // {Name: settings}
  const argObjs0 = buildArguments(prof.parameters.arguments);
  const modNames = Object.keys(mods);

  // scenarios: "all" (every modifier, in model order) + one per single modifier
  const scenarios = [['all', modNames]].concat(modNames.map(m => [m, [m]]));
  counts[tool] = { os_tested: cmd.os_tested, modifiers: modNames, per_scenario: {}, total: 0 };

  for (const [scenario, names] of scenarios) {
    let changedCount = 0;
    for (let i = 0; i < N; i++) {
      const seed = fnv1a32(`${SALT}|${tool}|${scenario}|${i}`);
      _rand = mulberry32(seed);
      const tokens = buildTokens(cmd);
      const original = render(tokens);
      let error = null;
      try {
        for (const nm of names) applyModifier(nm, mods[nm], tokens, buildArguments(prof.parameters.arguments));
      } catch (e) { error = String(e && e.message || e); }
      const variant = render(tokens);
      const changed = variant !== original;
      if (changed) changedCount++;
      ws.write(JSON.stringify({
        tool, scenario, variant_index: i, seed,
        original, variant, changed,
        case_only_change: !changed ? false : (variant.toLowerCase() === original.toLowerCase()),
        error,
      }) + '\n');
      total++;
    }
    counts[tool].per_scenario[scenario] = { n: N, changed: changedCount };
    counts[tool].total += N;
  }
}
ws.end();
fs.writeFileSync(path.join(OUTDIR, 'counts.json'), JSON.stringify({
  n_per_scenario: N, seed_salt: SALT, prng: 'mulberry32(seed=fnv1a32("salt|tool|scenario|index"))',
  tools: Object.keys(counts).length, total_variants: total, per_tool: counts,
}, null, 2));
console.log(`tools=${Object.keys(counts).length} total_variants=${total} -> ${outPath}`);
