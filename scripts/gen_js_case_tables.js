// Generates src/ruleproof/data/js_case_tables.json from this Node's ECMAScript String case
// mapping, for every BMP code unit. ArgFuscator runs in a browser/Node JS engine, so its
// RandomCase, Sed (/i) and Shorthands case behaviour follows these tables, which can differ
// from Python's Unicode database. Only code units whose mapping is not the identity are stored.
const flip = {}, upper = {}, lower = {};
for (let c = 0; c <= 0xFFFF; c++) {
  const s = String.fromCharCode(c);
  const lo = s.toLowerCase(), up = s.toUpperCase();
  const f = (lo === s) ? up : lo;
  if (f !== s) flip[c] = f;
  if (up !== s) upper[c] = up;
  if (lo !== s) lower[c] = lo;
}
const out = { generator: "scripts/gen_js_case_tables.js", node: process.version,
              unicode: process.versions.unicode, icu: process.versions.icu, flip, upper, lower };
require("fs").writeFileSync(process.argv[2], JSON.stringify(out));
console.log("flip", Object.keys(flip).length, "upper", Object.keys(upper).length,
            "lower", Object.keys(lower).length, "unicode", process.versions.unicode);
