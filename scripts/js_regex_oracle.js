// Oracle for tests/test_argfuscator_mods.py: JavaScript built-in semantics only (V8's RegExp,
// String.prototype.replace/match, Number.prototype.toString). It runs no ArgFuscator code.
// stdin: JSON [[kind, ...args], ...]; stdout: JSON results, one per item.
//   ["replace", source, flags, replacement, s]  -> [matched (bool), s.replace(re, replacement)]
//   ["ipmatch", s] -> null, or [index, text] of s.match('(?:[0-9]{1,3}\.){3}[0-9]{1,3}')
//   ["tostring", n] -> [String(n), n.toString(16)]
const fs = require("fs");
const items = JSON.parse(fs.readFileSync(0, "utf8"));
const out = items.map(it => {
  const k = it[0];
  if (k === "replace") {
    const re = new RegExp(it[1], it[2]);
    const s = it[4];
    return [s.match(re) !== null, s.replace(re, it[3])];
  }
  if (k === "ipmatch") {
    const m = it[1].match('(?:[0-9]{1,3}\.){3}[0-9]{1,3}');
    return m === null ? null : [m.index, m[0]];
  }
  if (k === "tostring") {
    return [it[1].toString(10), it[1].toString(16)];
  }
  throw new Error("unknown kind " + k);
});
process.stdout.write(JSON.stringify(out));
