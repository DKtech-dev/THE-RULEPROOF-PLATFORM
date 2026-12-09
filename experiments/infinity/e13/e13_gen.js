#!/usr/bin/env node
/* E13 (registry): the real ArgFuscator generator (bundle built from aeca415, identical to
 * E12's) on the solver-built originals of EVADABLE units, under author decision D6: strings
 * only, nothing executed, private outputs. Harness code (PRNG, DOM shim, bundle loading,
 * modifier construction, UI rendering) is copied from t25_conformance/t25_gen.js unchanged.
 *   node e13_gen.js --bundle B.js --models MODELS --inputs inputs.jsonl --out DIR
 */
/*
 * E12 (T25 conformance): run the REAL ArgFuscator generator (pinned commit, compiled by
 * ../windows_validation/gen_variants/build_bundle.sh) on harmless and synthetic command
 * strings, and write every output for the membership check (check_membership.py).
 *
 * Differences from run_harness.js (E9), on purpose:
 *  - the input is a command STRING, tokenised by ArgFuscator's own Modifier.CommandTokenise
 *    with the profile's argument vocabulary, as the web UI does (no hand-typed tokens);
 *  - inputs come from a JSONL file (make_inputs.py): {"id", "tool", "model", "command"}.
 * The sandbox, PRNG, DOM shim, constructor arguments and rendering are run_harness.js's,
 * copied verbatim. Outputs are strings only: nothing is executed.
 *
 *   node t25_gen.js --bundle B.js --models MODELS --inputs inputs.jsonl --out DIR --n 20 \
 *        [--seed-salt S] [--shard K/M] [--trace] [--only-ui-all]
 */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

function arg(name, def) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 && i + 1 < process.argv.length ? process.argv[i + 1] : def;
}
const BUNDLE   = arg('bundle');
const MODELS   = arg('models');
const INPUTS   = arg('inputs');
const OUTDIR   = arg('out', __dirname);
const N        = parseInt(arg('n', '20'), 10);
const SALT     = arg('seed-salt', '0');

if (!MODELS || !INPUTS || !BUNDLE) { console.error('--bundle, --models and --inputs are required'); process.exit(2); }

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

// ---- main (E13) ------------------------------------------------------------
// Inputs (one JSON per line): {uid, model, profile_json_index, command, mechanisms, n}.
// Scenarios: S1 = the witness's mechanisms, in UI order (empty -> one tokenise+render output);
//            S2 = every modifier of the profile, UI order.
// Output per (uid, scenario): the distinct rendered outputs with their counts.
const outPath = path.join(OUTDIR, 'e13_outputs.jsonl');
fs.mkdirSync(OUTDIR, { recursive: true });
const ws = fs.createWriteStream(outPath, { encoding: 'utf8' });
const modelCache = {};
let units = 0, tokFail = 0;
for (const line of fs.readFileSync(INPUTS, 'utf8').split('\n').filter(l => l.trim())) {
  const inp = JSON.parse(line);
  units++;
  const mp = path.join(MODELS, inp.model);
  const model = modelCache[mp] || (modelCache[mp] = JSON.parse(fs.readFileSync(mp, 'utf8')));
  const prof = model.profiles[inp.profile_json_index];
  const mods = prof.parameters.modifiers;
  const modNames = Object.keys(mods);
  const uiOrder = Object.keys(IMPL).filter(m => modNames.indexOf(m) >= 0)
                    .concat(modNames.filter(m => !(m in IMPL)));
  const want = new Set(inp.mechanisms || []);
  const s1 = uiOrder.filter(m => want.has(m));
  const missing = [...want].filter(m => modNames.indexOf(m) < 0);
  const scenarios = [['S1', s1, s1.length ? inp.n : 1], ['S2', uiOrder, inp.n]];
  for (const [scenario, names, n] of scenarios) {
    const distinct = {};
    let errors = 0, firstError = null;
    for (let i = 0; i < n; i++) {
      _rand = mulberry32(fnv1a32(`E13/v1|${inp.uid}|${scenario}|${i}`));
      let tokens;
      try {
        tokens = Modifier.CommandTokenise(inp.command, buildArguments(prof.parameters.arguments), null);
      } catch (e) { tokens = null; }
      if (!tokens || !tokens.length) { tokFail++; errors++; firstError = 'tokenise failed'; continue; }
      try {
        for (const nm of names) applyModifier(nm, mods[nm], tokens, buildArguments(prof.parameters.arguments));
        const v = render(tokens);
        distinct[v] = (distinct[v] || 0) + 1;
      } catch (e) { errors++; firstError = firstError || String(e && e.message || e); }
    }
    ws.write(JSON.stringify({ uid: inp.uid, scenario, modifiers: names, n, errors, first_error: firstError,
                              missing_mechanisms: missing, distinct }) + '\n');
  }
}
ws.end(() => console.log(JSON.stringify({ out: outPath, units, tokenise_failed: tokFail })));
