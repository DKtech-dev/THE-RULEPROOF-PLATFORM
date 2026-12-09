"""E2: validate the reference matcher (and the solver's DEAD/INERT proofs) on SigmaHQ's
real regression events. Each regression test names a rule id, a real event sample (JSON
dumped from EVTX) and the number of matches SigmaHQ CI expects.

Checks:
  M1 matcher fidelity: does the independent matcher fire on the real sample as SigmaHQ expects?
  M2 proof consistency: no rule the solver proved UNSATISFIABLE may fire on a real event, and
     no real positive event may be suppressed by an exclusion branch the solver proved INERT
     (i.e. if a branch is proven never to suppress a hit, the real hit cannot be suppressed by it).
Usage: python exp_regression_events.py <sigma_repo> <out.json>"""
import signal
import argparse
import sys, os, glob, json
from decimal import Decimal
import yaml
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from ruleproof.sigma import load_rules
from ruleproof import matcher
from ruleproof.semantics import PROFILES, SCALAR
from ruleproof.solver import Budget, solve
from ruleproof.structure import UnsupportedStructure, shadow_formula, exclusion_branches
from ruleproof.logic import And, Not


class _Timeout(Exception):
    pass


def _alarm(*_):
    raise _Timeout()


def flatten(rec):
    ev = rec.get("Event", rec)
    sysd = ev.get("System", {}) or {}
    out = {}
    data = ev.get("EventData") or ev.get("UserData") or {}
    if isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, dict) and not k.startswith("#"):
                for k2, v2 in v.items():
                    if not k2.startswith("#"):
                        out[k2] = v2
            elif not k.startswith("#"):
                out[k] = v
    # Windows Defender and some other providers name fields with spaces ("New Value"); Sigma rules
    # use the space-free form (NewValue), as SigmaHQ's own EVTX checker does. Add that alias.
    for k in [k for k in out if isinstance(k, str) and " " in k]:
        out.setdefault(k.replace(" ", ""), out[k])
    eid = sysd.get("EventID")
    if isinstance(eid, dict):
        eid = eid.get("#text")
    out["EventID"] = eid
    out["Channel"] = sysd.get("Channel")
    out["Provider_Name"] = ((sysd.get("Provider") or {}).get("#attributes") or {}).get("Name")
    return out


def read_events(path):
    t = open(path, encoding="utf-8", errors="replace").read().strip()
    dec = json.JSONDecoder(parse_float=Decimal)
    out, i = [], 0
    while i < len(t):
        while i < len(t) and t[i] in " \r\n\t":
            i += 1
        if i >= len(t):
            break
        obj, i = dec.raw_decode(t, i)
        out.extend(obj if isinstance(obj, list) else [obj])
    return out


def main(repo, outp, rule_seconds=30, semantic_profile=SCALAR):
    rules = {}
    for f in glob.glob(os.path.join(repo, "rules*", "**", "*.yml"), recursive=True):
        for r in load_rules(f):
            if r.rid:
                rules[r.rid] = r
    rows = []
    signal.signal(signal.SIGALRM, _alarm)
    infos = glob.glob(os.path.join(repo, "regression_data", "**", "info.yml"), recursive=True)
    print(len(rules), "rules;", len(infos), "regression folders", flush=True)
    for k, info in enumerate(infos, 1):
        if k % 25 == 0:
            print(k, "folders", flush=True)
        meta = yaml.safe_load(open(info))
        tests = meta.get("regression_tests_info") or []
        rid = ((meta.get("rule_metadata") or [{}])[0]).get("id")
        r = rules.get(rid)
        d = os.path.dirname(info)
        for t in tests:
            jf = os.path.join(d, f"{rid}.json")
            if not os.path.exists(jf) or r is None:
                rows.append({"rule": rid, "status": "no_rule_or_json"})
                continue
            evs = [flatten(e) for e in read_events(jf)]
            matcher_timeout = False
            signal.alarm(rule_seconds)
            try:
                res = [matcher.evaluate(r.doc, e, semantic_profile=semantic_profile) if r.ok else None for e in evs]
            except _Timeout:
                matcher_timeout = True
                res = [None] * len(evs)
            finally:
                signal.alarm(0)
            row = {"rule": rid, "title": r.title, "expected": t.get("match_count"), "events": len(evs),
                   "matches": sum(1 for x in res if x), "undecided": sum(1 for x in res if x is None),
                   "pipelines": bool(t.get("pipelines")), "matcher_timeout": matcher_timeout}
            # M2 proof consistency
            if r.ok:
              signal.alarm(rule_seconds)
              try:
                fired = [e for e, x in zip(evs, res) if x]
                sat = solve(r.formula, Budget(semantic_profile=semantic_profile))
                row["solver_rule_status"] = sat.status
                row["proof_violation"] = bool(fired) and sat.status == "UNSAT"
                inert_violations = 0
                sh = shadow_formula(r)
                for _, guard, bf, _ in exclusion_branches(r):
                    q = solve(And(sh, Not(r.formula), bf), Budget(semantic_profile=semantic_profile))
                    if q.status == "UNSAT":
                        for e in evs:
                            if (matcher.evaluate(r.doc, e, shadow=True, semantic_profile=semantic_profile) is True
                                    and matcher.evaluate(r.doc, e, semantic_profile=semantic_profile) is False
                                    and matcher.evaluate_guard(r.doc, guard, e, semantic_profile=semantic_profile) is True):
                                inert_violations += 1
                row["inert_proof_violations"] = inert_violations
              except _Timeout:
                row["solver_timeout"] = True
              except UnsupportedStructure:
                row["exclusion_structure_undecided"] = True
              finally:
                signal.alarm(0)
            rows.append(row)
    ok = [x for x in rows if "expected" in x]
    counted = [x for x in ok if x["expected"] is not None]
    agree = [x for x in counted if x["matches"] == x["expected"] and not x["undecided"]]
    # tests without match_count only state that the rule should fire on the sample
    uncounted = [x for x in ok if x["expected"] is None]
    summary = {"tests": len(ok), "tests_with_match_count": len(counted),
               "matcher_agrees_with_sigmahq_expected": len(agree),
               "tests_without_match_count": len(uncounted),
               "uncounted_tests_where_matcher_fires": sum(1 for x in uncounted if x["matches"] >= 1),
               "disagreements": [x["title"] for x in counted if x["matches"] != x["expected"]],
               "definitive_count_disagreements": sum(x["matches"] != x["expected"] and not x["undecided"]
                                                     for x in counted),
               "undecided_tests": sum(1 for x in ok if x["undecided"]),
               "matcher_timeouts": sum(x["matcher_timeout"] for x in ok),
               "solver_timeouts": sum(bool(x.get("solver_timeout")) for x in ok),
               "proof_violations": sum(1 for x in ok if x.get("proof_violation")),
               "inert_proof_violations": sum(x.get("inert_proof_violations", 0) for x in ok),
               "exclusion_structure_undecided": sum(bool(x.get("exclusion_structure_undecided")) for x in ok),
               "skipped": len(rows) - len(ok),
               "rule_seconds": rule_seconds, "semantic_profile": semantic_profile}
    json.dump({"summary": summary, "rows": rows}, open(outp, "w"), indent=1, default=str)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo")
    parser.add_argument("output")
    parser.add_argument("--rule-seconds", type=int, default=30)
    parser.add_argument("--semantic-profile", choices=PROFILES, default=SCALAR)
    args = parser.parse_args()
    if args.rule_seconds < 1:
        parser.error("--rule-seconds must be positive")
    main(args.repo, args.output, args.rule_seconds, args.semantic_profile)
