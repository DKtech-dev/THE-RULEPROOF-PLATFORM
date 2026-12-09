#!/usr/bin/env node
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
 *        [--seed-salt S] [--shard K/M] [--trace] [--only-ui-all] [--only-model-order]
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

// ---- main (E12) ------------------------------------------------------------
const TRACE = process.argv.indexOf('--trace') >= 0;
const ONLY_ALL = process.argv.indexOf('--only-ui-all') >= 0;
const ONLY_MODEL_ORDER = process.argv.indexOf('--only-model-order') >= 0;
const SHARD = arg('shard', '0/1').split('/').map(Number);
const outPath = path.join(OUTDIR, `outputs_${SHARD[0]}_of_${SHARD[1]}.jsonl`);
fs.mkdirSync(OUTDIR, { recursive: true });
const ws = fs.createWriteStream(outPath, { encoding: 'utf8' });
const modelCache = {};
let total = 0, inputs = 0, tokFail = 0;
const lines = fs.readFileSync(INPUTS, 'utf8').split('\n').filter(l => l.trim());
lines.forEach((line, li) => {
  if (li % SHARD[1] !== SHARD[0]) return;
  const inp = JSON.parse(line);
  inputs++;
  const mp = path.join(MODELS, inp.model);
  const model = modelCache[mp] || (modelCache[mp] = JSON.parse(fs.readFileSync(mp, 'utf8')));
  const ps = model.profiles;
  const pidx = ps.findIndex(p => p.platform === 'windows');
  const prof = ps[pidx >= 0 ? pidx : 0];
  const mods = prof.parameters.modifiers;
  const modNames = Object.keys(mods);
  // The web UI applies the checked options in document order. Correction (registry F-ORD,
  // 2026-12-07): after a profile is loaded, which is the default flow, ApplyTemplate moves the
  // options into the profile file's order, so 'all_model_order' is the UI's DEFAULT order. 'all'
  // is the class-registration (alphabetical) order, reachable by dragging. Scenario names are
  // kept unchanged so seeds and earlier results stay comparable.
  const uiOrder = Object.keys(IMPL).filter(m => modNames.indexOf(m) >= 0)
                    .concat(modNames.filter(m => !(m in IMPL)));
  let scenarios = [['all', uiOrder], ['all_model_order', modNames]].concat(modNames.map(m => [m, [m]]));
  if (ONLY_ALL) scenarios = scenarios.slice(0, 1);
  if (ONLY_MODEL_ORDER) scenarios = scenarios.slice(1, 2);   // F-ORD: the default order only
  let base;
  try {
    base = Modifier.CommandTokenise(inp.command, buildArguments(prof.parameters.arguments), null);
  } catch (e) { base = null; }
  if (!base || !base.length) {
    tokFail++;
    ws.write(JSON.stringify({ id: inp.id, tool: inp.tool, original: inp.command, error: 'tokenise failed' }) + '\n');
    return;
  }
  const original = render(base);
  const types = base.map(t => t.GetType ? t.GetType() : null);
  for (const [scenario, names] of scenarios) {
    for (let i = 0; i < N; i++) {
      const seed = fnv1a32(`${SALT}|${inp.id}|${scenario}|${i}`);
      _rand = mulberry32(seed);
      const tokens = Modifier.CommandTokenise(inp.command, buildArguments(prof.parameters.arguments), null);
      let error = null;
      const trace = [];
      try {
        for (const nm of names) {
          applyModifier(nm, mods[nm], tokens, buildArguments(prof.parameters.arguments));
          if (TRACE) trace.push([nm, render(tokens)]);
        }
      } catch (e) { error = String(e && e.message || e); }
      ws.write(JSON.stringify({ id: inp.id, tool: inp.tool, profile_json_index: pidx, scenario, i, seed,
                                original, input: inp.command, types: i === 0 && scenario === 'all' ? types : undefined,
                                variant: render(tokens), error, trace: TRACE ? trace : undefined }) + '\n');
      total++;
    }
  }
});
ws.end(() => console.log(JSON.stringify({ out: outPath, inputs, tokenise_failed: tokFail, outputs: total })));
