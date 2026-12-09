"""Resume an interrupted exp_universal.py run without losing completed pairs.

exp_universal.py (frozen OMEGA code) opens its record file with "w", so restarting it discards
finished pairs. This wrapper imports it unchanged, reads the existing records (ignoring a
malformed last line, the trace of an interrupted write), runs only the remaining
(rule, title, tool) pairs with the same scheduler and time limits, appends their records, and
then writes the summary over all records, exactly as exp_universal.main would.

    python resume_universal.py <exp_universal arguments ...>

The arguments are those of exp_universal.py (--rules --models --benign --out --modifiers --jobs
--timeout [--only]). Records produced by a resumed run are identical in form; the summary gets
"resumed": true and the number of pairs carried over.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "robustness"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))


def read_records(path):
    recs, bad = [], 0
    if not os.path.exists(path):
        return recs, bad
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            recs.append(json.loads(line))
        except json.JSONDecodeError:
            bad += 1
            if i < len(lines) - 2:
                raise SystemExit(f"malformed record in the middle of {path} (line {i + 1})")
    return recs, bad


def main(argv=None):
    import exp_universal as eu
    from ruleproof import argfuscator as af

    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--modifiers", choices=("all", "six", "regular"), default="all")
    ap.add_argument("--benign")
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    af.set_enabled(a.modifiers)
    os.makedirs(a.out, exist_ok=True)
    out = os.path.join(a.out, "universal_records.jsonl")
    old, bad = read_records(out)
    if bad:      # rewrite without the torn last line before appending
        with open(out, "w", encoding="utf-8") as fh:
            for r in old:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    done = {(r["rule"], r["title"], r["tool"]) for r in old}
    ts = [t for t in eu.tasks(a.models, a.rules) if a.only in t[0]]
    todo = [t for t in ts if (os.path.basename(t[0]), t[1], t[2]) not in done]
    print(f"{len(ts)} rule-tool pairs; {len(ts) - len(todo)} already done; {len(todo)} to run"
          + (f"; dropped {bad} torn line(s)" if bad else ""), flush=True)
    if not todo and not bad and os.path.exists(os.path.join(a.out, "universal_summary.json")):
        print("complete; summary kept unchanged", flush=True)
        return
    t0 = time.time()
    eu._load(a.models, a.rules, a.benign)
    recs = list(old)
    with open(out, "a", encoding="utf-8") as fh:
        for i, rec in enumerate(eu._schedule(todo, a.timeout, a.jobs), 1):
            recs.append(rec)
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            if i % 10 == 0:
                print(f"  {len(ts) - len(todo) + i}/{len(ts)} pairs, {time.time() - t0:.0f}s", flush=True)
    s = eu.summarise(recs)
    s["modifiers"] = sorted(af.ENABLED)
    s["elapsed_s_this_run"] = round(time.time() - t0, 1)
    s["resumed"] = True
    s["pairs_carried_over"] = len(ts) - len(todo)
    with open(os.path.join(a.out, "universal_summary.json"), "w", encoding="utf-8") as fh:
        json.dump(s, fh, indent=2)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
