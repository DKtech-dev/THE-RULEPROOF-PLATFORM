"""E5: do repaired rules still fire on real attack recordings?

SigmaHQ's regression_data holds, per rule, events recorded while the attack technique ran and
the number of matches SigmaHQ CI expects. For every such rule that has exclusions, this builds
the telemetry-free repair candidates (anchoring and catalogue carve-out), checks the three
whole-rule proofs, and replays the attack events through the original and each candidate.
A proven candidate must fire on every event the original fires on.
Usage: exp_attack_preservation.py <sigma_repo> <out.json> [--workers N]
"""
import argparse
import glob
import importlib.util
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import yaml  # noqa: E402

from ruleproof import analyses, matcher, repair  # noqa: E402
from ruleproof.limits import WallTimeout, wall_limit  # noqa: E402
from ruleproof.profiles import ProfileError, profile_for  # noqa: E402
from ruleproof.sigma import compile_rule, load_rules  # noqa: E402
from ruleproof.structure import exclusion_only_ids  # noqa: E402

_spec = importlib.util.spec_from_file_location("e2", os.path.join(HERE, "exp_regression_events.py"))
E2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(E2)
RULES = {}


def _init(repo):
    for f in glob.glob(os.path.join(repo, "rules*", "**", "*.yml"), recursive=True):
        for r in load_rules(f):
            if r.rid:
                RULES[r.rid] = r


def one(info):
    meta = yaml.safe_load(open(info))
    rid = ((meta.get("rule_metadata") or [{}])[0]).get("id")
    rule = RULES.get(rid)
    path = os.path.join(os.path.dirname(info), f"{rid}.json")
    if rule is None or not rule.ok or not os.path.exists(path) or not exclusion_only_ids(rule):
        return None
    events = [E2.flatten(e) for e in E2.read_events(path)]
    row = {"rule": rule.title, "id": rid, "events": len(events)}
    try:
        with wall_limit(120):
            original = [matcher.evaluate(rule.doc, e) for e in events]
            row["original_fires"] = sum(v is True for v in original)
            base = analyses.exclusions(rule)
            row["verdict"] = base.get("verdict")
            candidates = []
            anchored = repair._anchor_candidate(rule)
            if anchored:
                candidates.append(("anchor", anchored[0]))
            try:
                prof = profile_for(rule)
                carve = repair._carve_candidate(rule, base, prof, {})
                if carve:
                    candidates.append(("carve-out", carve[0]))
            except (ProfileError, ValueError):
                pass
            row["candidates"] = []
            for cid, doc in candidates:
                candidate = compile_rule(doc, rule.path)
                proofs = repair.prove(rule, candidate, {})
                fired = [matcher.evaluate(candidate.doc, e) for e in events]
                row["candidates"].append({
                    "id": cid, "proven": bool(proofs.get("proven")),
                    "preservation": proofs["preservation"],
                    "fires": sum(v is True for v in fired),
                    "lost_attack_events": sum(o is True and n is not True for o, n in zip(original, fired))})
    except WallTimeout:
        row["timeout"] = True
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo"); ap.add_argument("out"); ap.add_argument("--workers", type=int, default=5)
    a = ap.parse_args()
    infos = sorted(glob.glob(os.path.join(a.repo, "regression_data", "**", "info.yml"), recursive=True))
    started = time.perf_counter()
    with ProcessPoolExecutor(a.workers, initializer=_init, initargs=(a.repo,)) as ex:
        rows = [r for r in ex.map(one, infos, chunksize=4) if r]
    cands = [c for r in rows for c in r.get("candidates", [])]
    proven = [c for c in cands if c["proven"]]
    summary = {"regression_rules_with_exclusions": len(rows), "timeouts": sum(bool(r.get("timeout")) for r in rows),
               "rules_firing_on_their_attack_data": sum(r.get("original_fires", 0) > 0 for r in rows),
               "candidates": len(cands), "proven_candidates": len(proven),
               "proven_candidates_losing_attack_events": sum(c["lost_attack_events"] > 0 for c in proven),
               "unproven_candidates_losing_attack_events": sum(c["lost_attack_events"] > 0 for c in cands if not c["proven"]),
               "attack_events_replayed": sum(r["events"] for r in rows),
               "wall_seconds": time.perf_counter() - started}
    json.dump({"summary": summary, "rows": rows}, open(a.out, "w"), indent=1)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
