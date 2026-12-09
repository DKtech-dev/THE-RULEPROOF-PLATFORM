#!/usr/bin/env node
/*
 * Limitation L25 (ArgFuscator RandomCase): JavaScript's String.prototype.toUpperCase /
 * toLowerCase implement full Unicode case mapping, where a SINGLE code point can map to
 * TWO or THREE code points (e.g. 'ß'(U+00DF) -> "SS", 'ﬁ'(U+FB01) -> "FI").
 *
 * RandomCase.ts does:  x ? char.toUpperCase() : char.toLowerCase()
 * and pushes the RESULT as one array element, so a one-character token position can
 * expand to a multi-character string. Windows' case-insensitive matching
 * (RtlDowncaseUnicodeChar / LCMapStringEx / CompareStringOrdinal with ignoreCase) is
 * one-to-one per UTF-16 code unit (simple case folding), so these expansions are NOT
 * case-equivalent to the original on Windows -- the hypothesis this file enumerates and
 * run_validation.ps1 tests on real Windows.
 *
 * This script enumerates, over the Basic Multilingual Plane (U+0000..U+FFFF), every code
 * point whose toUpperCase (and, separately, toLowerCase) yields a string of length != 1,
 * and writes them to multichar_case.json.
 *
 * Run:  node compute_multichar.js [outfile]
 */
'use strict';
const fs = require('fs');
const out = process.argv[2] || require('path').join(__dirname, 'multichar_case.json');

function scan(which) {
  const res = [];
  for (let cp = 0; cp <= 0xFFFF; cp++) {
    // skip surrogate range (not standalone characters)
    if (cp >= 0xD800 && cp <= 0xDFFF) continue;
    const ch = String.fromCharCode(cp);
    const mapped = which === 'upper' ? ch.toUpperCase() : ch.toLowerCase();
    // length here is UTF-16 code-unit length; all mapped outputs for BMP inputs are BMP.
    if (mapped.length !== 1) {
      res.push({
        cp: 'U+' + cp.toString(16).toUpperCase().padStart(4, '0'),
        char: ch,
        maps_to: mapped,
        out_len: mapped.length,
        maps_to_cps: Array.from(mapped).map(c => 'U+' + c.codePointAt(0).toString(16).toUpperCase().padStart(4, '0')),
      });
    }
  }
  return res;
}

const upper = scan('upper');
const lower = scan('lower');
const data = {
  description: 'BMP code points whose JS String.prototype.toUpperCase/toLowerCase expands to more than one UTF-16 code unit (ArgFuscator RandomCase, Limitation L25).',
  node_version: process.version,
  unicode_note: 'Reflects the ICU/Unicode version built into this Node runtime; the exact set can shift very slightly between Node/ICU versions. Recompute with the Node you ship.',
  toUpperCase: { count: upper.length, chars: upper },
  toLowerCase: { count: lower.length, chars: lower },
};
fs.writeFileSync(out, JSON.stringify(data, null, 2));
console.log(`toUpperCase multi-char BMP code points: ${upper.length}`);
console.log(`toLowerCase multi-char BMP code points: ${lower.length}`);
const byLen = upper.reduce((a, x) => (a[x.out_len] = (a[x.out_len] || 0) + 1, a), {});
console.log('toUpperCase output-length histogram:', JSON.stringify(byLen));
console.log('examples:', upper.slice(0, 6).map(x => `${x.char}(${x.cp})->${x.maps_to}`).join(', '));
console.log('wrote ' + out);
