#!/usr/bin/env python3
"""E9(c): Windows command-line tokenisation, checked with argv_echo.exe (Windows only).

Two sets of command lines are passed verbatim to CreateProcessW (`subprocess` with a string
command line: lpApplicationName = argv_echo.exe, lpCommandLine = the exact string):
1. the 11 documented cases of argv_echo.expected.json, where argv_w[1:] and argv_crt[1:] must
   equal expected_argv[1:];
2. every generator variant in gen_variants/variants.jsonl, and each original. A line's own
   first token (the program name) is replaced by `argv_echo.exe`; the rest of the line is kept
   byte for byte. For each line the check records whether CommandLineToArgvW (argv_w), the CRT
   (argv_crt) and the reference splitter `expected_splits.split_commandline` agree on argv[1:].

The output, `argv_results.json`, holds aggregate counts and, for disagreements only, the
variant's identifiers (tool, scenario, index) and the three splits. The variants come from
harmless commands only.

  python argv_check.py --exe argv_echo.exe --variants ../gen_variants/variants.jsonl --out argv_results.json
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from expected_splits import split_argv0, split_commandline  # noqa: E402


def run(exe, cmdline):
    p = subprocess.run(cmdline, executable=exe, capture_output=True, timeout=15)
    return json.loads(p.stdout.decode("ascii"))


def retarget(line):
    i = 0
    while i < len(line) and line[i] in " \t":
        i += 1
    _, j = split_argv0(line, i)
    return "argv_echo.exe" + line[j:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--variants", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    exp = json.load(open(os.path.join(HERE, "argv_echo.expected.json"), encoding="utf-8"))
    out = {"documented_cases": {"total": 0, "argv_w_ok": 0, "argv_crt_ok": 0, "failures": []}}
    D = out["documented_cases"]
    for c in exp["cases"]:
        r = run(a.exe, c["commandline"])
        D["total"] += 1
        okw, okc = r["argv_w"][1:] == c["expected_argv"][1:], r["argv_crt"][1:] == c["expected_argv"][1:]
        D["argv_w_ok"] += okw
        D["argv_crt_ok"] += okc
        if not (okw and okc):
            D["failures"].append({"commandline": c["commandline"], "got_w": r["argv_w"],
                                  "got_crt": r["argv_crt"], "expected": c["expected_argv"]})
    V = {"lines": 0, "originals": 0, "w_eq_crt": 0, "w_eq_ref": 0, "crt_eq_ref": 0,
         "all_three_agree": 0, "errors": 0, "disagreements": []}
    seen = set()
    for line in open(a.variants, encoding="utf-8"):
        v = json.loads(line)
        for kind, text in (("original", v["original"]), ("variant", v["variant"])):
            if kind == "original":
                if text in seen:
                    continue
                seen.add(text)
                V["originals"] += 1
            cl = retarget(text)
            try:
                r = run(a.exe, cl)
            except Exception as e:                      # reported, never dropped
                V["errors"] += 1
                V["disagreements"].append({"id": [v["tool"], v["scenario"], v["variant_index"], kind],
                                           "error": f"{type(e).__name__}: {e}"})
                continue
            ref = split_commandline(cl)[1:]
            w, c = r["argv_w"][1:], r["argv_crt"][1:]
            V["lines"] += 1
            V["w_eq_crt"] += w == c
            V["w_eq_ref"] += w == ref
            V["crt_eq_ref"] += c == ref
            V["all_three_agree"] += (w == c == ref)
            if not (w == c == ref):
                V["disagreements"].append({"id": [v["tool"], v["scenario"], v["variant_index"], kind],
                                           "argv_w": w, "argv_crt": c, "reference": ref})
    out["variants"] = V
    json.dump(out, open(a.out, "w", encoding="utf-8"), indent=1, ensure_ascii=True)
    print(json.dumps({"documented": {k: D[k] for k in ("total", "argv_w_ok", "argv_crt_ok")},
                      "variants": {k: V[k] for k in V if k != "disagreements"}}, indent=1))


if __name__ == "__main__":
    main()
