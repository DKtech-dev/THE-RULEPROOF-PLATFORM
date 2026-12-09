"""E13: redundant search identifiers in a rule corpus.

For every satisfiable rule, each referenced search identifier is tested: is the rule equivalent
to itself with the identifier replaced by true, or by false? Both checks are solver refutations
of A ∧ ¬B and B ∧ ¬A. Each finding is then confirmed independently by a certificate (claim
`equivalent` between the rule and the rewritten rule) where the certificate fragment allows,
and by Z3 on the compiled formulas.

Usage: exp_redundancy.py <rules_dir> <out.json> [--workers 4 --rule-seconds 10]
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import copy
import glob
import json
import multiprocessing
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, os.path.join(HERE, "..", "tests"))


def _rewritten(doc, name, constant):
    """The rule with one identifier replaced by an always-true or never-true selection, as a
    Sigma document the separate certificate checker can read."""
    from ruleproof.sigma import parse_condition, resolve_of
    new = copy.deepcopy(doc)
    det = new["detection"]
    ids = [k for k in det if k != "condition"]
    conds = det["condition"] if isinstance(det["condition"], list) else [det["condition"]]

    def render(node):
        kind = node[0]
        if kind == "id":
            return node[1]
        if kind == "not":
            return f"not ({render(node[1])})"
        if kind in ("and", "or"):
            return "(" + f" {kind} ".join(render(c) for c in node[1]) + ")"
        if kind == "of":
            names = resolve_of(node[2], ids)
            joiner = " or " if node[1] == 1 else " and "
            return "(" + joiner.join(names) + ")"
        raise ValueError(kind)

    rendered = [render(parse_condition(c)) for c in conds]
    det["condition"] = rendered if len(rendered) > 1 else rendered[0]
    # Always true: the marker field is null-or-missing, or it is present. Never true: the marker
    # holds the value "x" (present and non-null) and is absent at the same time.
    marker = "RuleproofConstant"
    det[name] = ([{marker: None}, {f"{marker}|exists": True}] if constant
                 else {marker: "x", f"{marker}|exists": False})
    return new


def analyse(path, seconds):
    from ruleproof import analyses, clear_caches, certificate as C
    from ruleproof.limits import WallTimeout, wall_limit
    from ruleproof.sigma import load_rules, compile_rule, dump_rule
    from ruleproof.logic import And, Not, TRUE, FALSE
    from ruleproof.sigma import cond_to_formula
    rows = []
    for rule in load_rules(path):
        clear_caches()
        row = {"path": path, "title": rule.title, "id": rule.rid}
        start = time.perf_counter()
        try:
            with wall_limit(seconds) as deadline:
                out = analyses.check(rule, {"deadline": deadline})
            row["status"] = out["rule_satisfiable"]["status"]
            row["redundant"] = out.get("redundant_identifiers", {})
        except WallTimeout:
            row["status"] = "TIMEOUT"
        row["seconds"] = round(time.perf_counter() - start, 3)
        confirmations = {}
        for name, how in row.get("redundant", {}).items():
            conf = {}
            try:
                import z3_oracle
                for label, constant in (("true", TRUE), ("false", FALSE)):
                    if how in (label, "both"):
                        variant = cond_to_formula(rule.cond_ast, dict(rule.ids, **{name: constant}))
                        a = z3_oracle.z3_status(And(rule.formula, Not(variant)))
                        b = z3_oracle.z3_status(And(variant, Not(rule.formula)))
                        conf[f"z3_{label}"] = [a, b]
            except NotImplementedError:
                conf["z3"] = "n/a"
            with tempfile.TemporaryDirectory() as tmp:
                label = "false" if how in ("false", "both") else "true"
                variant_doc = _rewritten(rule.doc, name, label == "true")
                if compile_rule(variant_doc).ok:
                    pa, pb = os.path.join(tmp, "a.yml"), os.path.join(tmp, "b.yml")
                    with open(pa, "w") as fa:
                        fa.write(dump_rule(rule.doc))
                    with open(pb, "w") as fb:
                        fb.write(dump_rule(variant_doc))
                    try:
                        with wall_limit(30):
                            proof = C.certify([pa, pb], "equivalent")
                            C.verify(json.loads(C.serialize(proof)), [pa, pb], claim="equivalent")
                        conf["certificate"] = "verified"
                    except WallTimeout:
                        conf["certificate"] = "timeout"
                    except C.CertificateError as exc:
                        conf["certificate"] = f"unavailable: {str(exc)[:60]}"
            confirmations[name] = conf
        row["confirmations"] = confirmations
        rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rules")
    ap.add_argument("out")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--rule-seconds", type=float, default=10.0)
    args = ap.parse_args()
    code = subprocess.run(["git", "-C", HERE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    paths = sorted(glob.glob(os.path.join(args.rules, "**", "*.yml"), recursive=True))
    rows, start = [], time.time()
    with ProcessPoolExecutor(args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        for future in as_completed([pool.submit(analyse, p, args.rule_seconds) for p in paths]):
            rows.extend(future.result())
    rows.sort(key=lambda r: r["path"])
    found = [r for r in rows if r.get("redundant")]
    out = {"ruleproof_commit": code, "rules": len(rows), "elapsed_s": round(time.time() - start, 1),
           "rules_with_redundant_identifiers": len(found),
           "identifiers": sum(len(r["redundant"]) for r in found), "rows": rows}
    with open(args.out, "w") as stream:
        json.dump(out, stream, indent=1)
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
    for r in found:
        print(r["path"].split("rules/")[-1], r["redundant"], r["confirmations"])


if __name__ == "__main__":
    main()
