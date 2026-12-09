#!/usr/bin/env python3
"""E12 inputs: harmless commands (H) and synthetic commands (S), as JSONL for t25_gen.js.

(H) the 41 commands of ../windows_validation/harmless_commands.json, rendered as strings.
(S) for every ArgFuscator model with a windows profile, K seeded random commands. Each is the
    tool name (bare, with .exe, path-qualified or quoted) followed by 1 to 6 tokens. A token is
    an option from the profile's own argument vocabulary (with a value when the option takes
    one) or a value fragment. Values are benign by construction: reserved domains and
    addresses (RFC 2606, RFC 5737), a temp path, numbers, plain words, and words with
    characters whose case mapping is special (multi-character upper case, dotted and dotless
    i, long s, Kelvin sign, ligatures), plus quoting, carets, percent signs, commas, '=' and ':'.
    The models' example commands are never read. Nothing is executed.

  python make_inputs.py --models MODELS --harmless H.json --k 250 --seed 12 --out inputs.jsonl
"""
import argparse
import json
import os
import random
import sys

VALUES = ["C:\\Temp\\rp_test.txt", "\"C:\\Program Files\\RuleProof Test\\a b.txt\"", "C:/Temp/rp_test.txt",
          "\\\\localhost\\c$\\Temp\\rp.txt", "..\\rp\\x.dat", "http://example.invalid/rp/a.txt",
          "https://example.invalid:8443/x?y=1", "http://192.0.2.10/rp", "192.0.2.10", "198.51.100.7",
          "203.0.113.5:8080", "localhost", "RuleProofTest", "rp_value", "12345", "0x1F", "-1", "a,b,c",
          "name=rp", "key:value", "%TEMP%\\rp.txt", "r^p", "\"quoted value\"", "'single'",
          "stra\u00dfe", "\ufb01le", "\ufb05op", "\ufb06art", "\u0130stanbul", "d\u0131r", "\u017ftat",
          "\u212aelvin", "\u0149", "\u01f0", "\u1e96", "\u0390", "\u00e9t\u00e9", "\u03a3\u03c3\u03c2", "x\u00a0y"]


def render(tokens):
    out = ""
    for i, t in enumerate(tokens):
        out += t
        if i < len(tokens) - 1 and t[-1:] not in ("=", ":"):
            out += " "
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True)
    ap.add_argument("--harmless", required=True)
    ap.add_argument("--k", type=int, default=250)
    ap.add_argument("--seed", type=int, default=12)
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-expanding", action="store_true",
                    help="set S4: drop value fragments with a multi-character upper case (model v4 domain D4)")
    ap.add_argument("--set-name", default="S")
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    values = VALUES
    if a.no_expanding:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "src"))
        from ruleproof import argfuscator as af
        exp = af.expanding()
        values = [v for v in VALUES if not any(c in exp for c in v)]
    n_h = n_s = 0
    with open(a.out, "w", encoding="utf-8") as fo:
        for c in ([] if a.no_expanding else json.load(open(a.harmless, encoding="utf-8"))["commands"]):
            fo.write(json.dumps({"id": f"H-{c['tool']}", "set": "H", "tool": c["tool"], "model": c["model"],
                                 "command": render([t["text"] for t in c["command"]])}) + "\n")
            n_h += 1
        for fn in sorted(os.listdir(a.models)):
            if not fn.endswith(".json"):
                continue
            m = json.load(open(os.path.join(a.models, fn), encoding="utf-8"))
            prof = next((p for p in m.get("profiles", []) if p.get("platform") == "windows"), None)
            if prof is None:
                continue
            tool = fn[:-5].lower()
            vocab = [(o, int(x.get("ValueCount") or 0)) for x in prof["parameters"].get("arguments") or []
                     for o in x.get("Arguments", [])]
            for k in range(a.k):
                head = rnd.choice([tool, tool + ".exe", "C:\\Windows\\System32\\" + tool + ".exe",
                                   "\"C:\\Windows\\System32\\" + tool + ".exe\"", tool.upper()])
                toks = [head]
                for _ in range(rnd.randint(1, 6)):
                    if vocab and rnd.random() < 0.6:
                        o, vc = rnd.choice(vocab)
                        toks.append(o)
                        toks += [rnd.choice(values) for _ in range(min(vc, 2))]
                    else:
                        toks.append(rnd.choice(values))
                fo.write(json.dumps({"id": f"{a.set_name}-{tool}-{k}", "set": a.set_name, "tool": tool, "model": fn,
                                     "command": render(toks)}, ensure_ascii=True) + "\n")
                n_s += 1
    print(json.dumps({"harmless": n_h, "synthetic": n_s, "out": a.out}))


if __name__ == "__main__":
    main()
