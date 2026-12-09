"""E16: replay RuleProof witnesses through RSigma, an evaluator that shares no code with it.

Part A: for every rule of the corpus with a SAT verdict, the replayed witness event must make
RSigma fire that rule. Part B: for a seeded random sample of decided history edits with a SAT
direction, the direction's witness must make RSigma fire the expected version and not the
other one. Disagreements are recorded with the event for manual analysis; they are semantic
differences between two implementations, not automatically errors of either.

Usage: exp_rsigma_replay.py <sigma_repo> <e10o.jsonl> <out.json> [--rsigma PATH] [--sample 600]
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))

from ruleproof import analyses as A, clear_caches  # noqa: E402
from ruleproof.limits import WallTimeout, wall_limit  # noqa: E402
from ruleproof.sigma import compile_rule, load_rules, load_yaml_docs  # noqa: E402
from ruleproof.solver import SAT  # noqa: E402


def rsigma_fires(rsigma, rule_text, event):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "r.yml")
        with open(path, "w", encoding="utf-8") as stream:
            stream.write(rule_text)
        proc = subprocess.run([rsigma, "engine", "eval", "-r", path, "-e", json.dumps(event),
                               "--output-format", "ndjson", "-q", "--no-stats"],
                              capture_output=True, text=True, timeout=30)
    if proc.returncode != 0:
        return None, proc.stderr.strip()[-300:]
    # RSigma 0.28 exits 0 when it could not load the rule ("Loaded 0 rules", for example on an
    # empty title); that is a load error, not a decision that the event does not match.
    if "Loaded 0 rules" in proc.stderr or "parse errors" in proc.stderr:
        return None, proc.stderr.strip()[-300:]
    return bool(proc.stdout.strip()), None


def part_a(rsigma, rules_dir, seconds):
    rows = []
    for dirpath, _, files in os.walk(rules_dir):
        for name in sorted(files):
            if not name.endswith(".yml"):
                continue
            path = os.path.join(dirpath, name)
            rules = load_rules(path)
            if len(rules) != 1 or not rules[0].ok:
                continue
            clear_caches()
            try:
                with wall_limit(seconds) as deadline:
                    res = A.check(rules[0], {"deadline": deadline})["rule_satisfiable"]
            except WallTimeout:
                continue
            if res["status"] != SAT:
                continue
            with open(path, encoding="utf-8") as stream:
                text = stream.read()
            fired, err = rsigma_fires(rsigma, text, res["witness"])
            rows.append({"path": os.path.relpath(path, rules_dir), "witness": res["witness"], "rsigma": fired,
                         "error": err})
    return rows


def part_b(rsigma, repo, e10_path, sample, seconds, seed=16):
    rows = [json.loads(line) for line in open(e10_path)]
    pool = [r for r in rows if r.get("kind") == "row" and r.get("outcome") == "detection-changed"
            and not r.get("multi_document") and not r.get("logsource_changed")
            and r.get("verdict") in ("BROADENED", "NARROWED", "CHANGED")]
    random.Random(seed).shuffle(pool)
    out = []
    for r in pool[:sample]:
        texts = [subprocess.run(["git", "-C", repo, "cat-file", "-p", oid], capture_output=True, text=True).stdout
                 for oid in (r["old"], r["new"])]
        docs = [load_yaml_docs(t)[0] for t in texts]
        ra, rb = compile_rule(docs[0], "a"), compile_rule(docs[1], "b")
        clear_caches()
        try:
            with wall_limit(seconds) as deadline:
                res = A.diff(ra, rb, {"deadline": deadline})
        except WallTimeout:
            out.append({"pair": [r["old"], r["new"]], "skipped": "timeout"})
            continue
        for direction, fire_old in (("lost_detections", True), ("new_matches", False)):
            part = res[direction]
            if part["status"] != SAT:
                continue
            w = part["witness"]
            old_fired, e1 = rsigma_fires(rsigma, texts[0], w)
            new_fired, e2 = rsigma_fires(rsigma, texts[1], w)
            agree = None if None in (old_fired, new_fired) else (old_fired == fire_old and new_fired == (not fire_old))
            out.append({"pair": [r["old"], r["new"]], "path": r["path"], "direction": direction, "witness": w,
                        "rsigma_old": old_fired, "rsigma_new": new_fired, "agree": agree,
                        "errors": [e for e in (e1, e2) if e]})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("e10")
    ap.add_argument("out")
    ap.add_argument("--rsigma", default=os.path.expanduser("~/.cargo/bin/rsigma"))
    ap.add_argument("--sample", type=int, default=600)
    ap.add_argument("--seconds", type=float, default=5.0)
    args = ap.parse_args()
    version = subprocess.run([args.rsigma, "--version"], capture_output=True, text=True).stdout.strip()
    a = part_a(args.rsigma, os.path.join(args.repo, "rules"), args.seconds)
    b = part_b(args.rsigma, args.repo, args.e10, args.sample, args.seconds)
    summary = {
        "rsigma": version,
        "A_rules_with_witness": len(a),
        "A_rsigma_fires": sum(1 for x in a if x["rsigma"] is True),
        "A_rsigma_silent": sum(1 for x in a if x["rsigma"] is False),
        "A_rsigma_error": sum(1 for x in a if x["rsigma"] is None),
        "B_directions": sum(1 for x in b if "direction" in x),
        "B_agree": sum(1 for x in b if x.get("agree") is True),
        "B_disagree": sum(1 for x in b if x.get("agree") is False),
        "B_error": sum(1 for x in b if "direction" in x and x.get("agree") is None),
    }
    with open(args.out, "w") as stream:
        json.dump({"summary": summary, "part_a": a, "part_b": b}, stream, indent=1, default=str)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
