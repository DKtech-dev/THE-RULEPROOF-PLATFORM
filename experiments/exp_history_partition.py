"""E10 (1.0.0rc3): every rule edit in SigmaHQ's history, resumable, with the complete pair partition.

Differences from experiments/exp_history.py (E10, rc2), all recorded per row:
  * every pair gets an outcome; nothing is set aside: unparsable pairs record which version
    fails and why; multi-document (collection) files are expanded as pySigma does and compared
    rule by rule;
  * metadata-only uses the semantic logsource scope (logsource.definition is documentation);
  * each version's validity under pySigma (SQLite conversion) is recorded, so edits of
    versions with no deployed meaning are a separate category;
  * three verdicts are kept apart: `verdict` (same scope, reference semantics), `aggregation`
    (count aggregations lifted, T-AGG) and `contract` (windows-sysmon deployment contract for
    logsource changes);
  * rows are appended to a JSONL file as they finish; a restart skips finished pairs.

Usage: exp_history_partition.py <sigma_repo> <out.jsonl> [--workers 3] [--rule-seconds 5] [--cert-seconds 30]
       [--limit N] [--no-certificates]
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import multiprocessing
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "experiments"))

import exp_history as H  # noqa: E402  (pair enumeration, blob reader, baselines, oracles)

_COMBINE = {"EQUIVALENT": 0, "BROADENED": 1, "NARROWED": 2, "CHANGED": 3}


def _pair_key(p):
    return f"{p['old']}:{p['new']}"


def _versions(data):
    from ruleproof.sigma import load_yaml_docs, expand_collection
    text = data.decode("utf-8")
    docs = [d for d in load_yaml_docs(text) if d is not None]
    return docs, expand_collection(docs)


def _scope(doc):
    from ruleproof.sigma import logsource_scope
    return logsource_scope(doc.get("logsource", {})) if isinstance(doc, dict) else doc


def _same(a, b):
    return (isinstance(a, dict) and isinstance(b, dict) and a.get("detection") == b.get("detection")
            and _scope(a) == _scope(b))


def _one(a, b, path, seconds):
    """Verdicts for one pair of rule documents."""
    from ruleproof import analyses as A, aggregation, clear_caches
    from ruleproof.limits import WallTimeout, wall_limit
    from ruleproof.sigma import compile_rule
    clear_caches()
    out = {}
    ra, rb = compile_rule(a, path), compile_rule(b, path)
    out["errors"] = [ra.error, rb.error]
    out["logsource_changed"] = ra.scope != rb.scope
    start = time.perf_counter()
    try:
        with wall_limit(seconds) as deadline:
            res = A.diff(ra, rb, {"deadline": deadline})
        out["verdict"] = res["verdict"]
        for key in ("lost_detections", "new_matches"):
            part = res[key]
            out[key] = {"status": part["status"], "witness_confirmed": part.get("witness_confirmed", False)}
            if part["status"] not in ("SAT", "UNSAT"):
                out[key]["reasons"] = part.get("reasons", [])[:2]
        if res.get("logsource_change"):
            out["detection_logic"] = res["logsource_change"]["detection_logic"]
    except WallTimeout:
        out["verdict"] = "UNDETERMINED"
        out["timeout"] = True
    if out["verdict"] == "UNDETERMINED" and any(e and ("pipe" in e or "timeframe" in e) for e in out["errors"]):
        try:
            with wall_limit(seconds) as deadline:
                lifted = aggregation.diff(a, b, {"deadline": deadline})
            out["aggregation"] = {"verdict": lifted["verdict"], "reason": lifted.get("reason")}
        except WallTimeout:
            out["aggregation"] = {"verdict": "UNDETERMINED", "reason": "timeout"}
    if out["logsource_changed"] and ra.ok and rb.ok:
        from ruleproof.contracts import diff_under_contract
        try:
            with wall_limit(seconds) as deadline:
                under = diff_under_contract(a, b, "windows-sysmon", {"deadline": deadline})
            out["contract"] = {"verdict": under["verdict"], "reason": under.get("reason")}
            for key in ("lost_detections", "new_matches"):
                if key in under:
                    out["contract"][key] = {"status": under[key]["status"],
                                            "witness_confirmed": under[key].get("witness_confirmed", False)}
        except WallTimeout:
            out["contract"] = {"verdict": "UNDETERMINED", "reason": "timeout"}
    out["seconds"] = round(time.perf_counter() - start, 4)
    out["_rules"] = (ra, rb)
    return out


def analyse(pair, seconds, cert_seconds, certificates):
    row = {k: pair.get(k) for k in ("commit", "time", "subject", "path", "renamed", "old", "new")}
    old, new = H._blob(pair["old"]), H._blob(pair["new"])
    parsed = []
    for name, data in (("old", old), ("new", new)):
        try:
            parsed.append(_versions(data))
        except Exception as exc:  # noqa: BLE001 - classified, never hidden
            parsed.append(None)
            row.setdefault("unparsable", {})[name] = f"{type(exc).__name__}: {str(exc)[:160]}"
    if None in parsed:
        row["outcome"] = "unparsable"
        return row
    (docs_a, rules_a), (docs_b, rules_b) = parsed
    for name, rules in (("old", rules_a), ("new", rules_b)):
        if not rules:
            row.setdefault("unparsable", {})[name] = "no rule document"
    if not (rules_a and rules_b):
        row["outcome"] = "unparsable"
        return row
    multi = len(docs_a) != 1 or len(docs_b) != 1
    row["multi_document"] = multi
    if len(rules_a) == len(rules_b) and all(_same(x, y) for x, y in zip(rules_a, rules_b)):
        row["outcome"] = "metadata-only"
        return row
    row["outcome"] = "detection-changed"
    qa, qb = H._queries(old.decode("utf-8")), H._queries(new.decode("utf-8"))
    row["pysigma_valid"] = [not isinstance(qa, dict), not isinstance(qb, dict)]
    row["pysigma"] = ("error" if isinstance(qa, dict) or isinstance(qb, dict)
                      else "same-query" if qa == qb else "different-query")
    if multi:
        if len(rules_a) != len(rules_b):
            row["verdict"] = "UNDETERMINED"
            row["collection"] = {"reason": f"rule count changed {len(rules_a)} -> {len(rules_b)}"}
            return row
        parts = [_one(x, y, pair["path"], seconds) for x, y in zip(rules_a, rules_b)]
        for p in parts:
            p.pop("_rules")
        verdicts = [p["verdict"] for p in parts]
        row["collection"] = {"rules": len(parts), "verdicts": verdicts,
                             "reasons": [[x for k in ("lost_detections", "new_matches")
                                          for x in p.get(k, {}).get("reasons", [])][:2]
                                         + (["timeout"] if p.get("timeout") else []) for p in parts]}
        if "UNDETERMINED" in verdicts:
            row["verdict"] = "UNDETERMINED"
        else:
            kinds = {v for v in verdicts if v != "EQUIVALENT"}
            row["verdict"] = ("EQUIVALENT" if not kinds else kinds.pop() if len(kinds) == 1 else "CHANGED")
        row["logsource_changed"] = any(p["logsource_changed"] for p in parts)
        row["errors"] = [e for p in parts for e in p["errors"] if e]
        return row
    one = _one(rules_a[0], rules_b[0], pair["path"], seconds)
    ra, rb = one.pop("_rules")
    row.update(one)
    if row["verdict"] in ("EQUIVALENT", "BROADENED", "NARROWED"):
        if row["verdict"] in ("EQUIVALENT", "BROADENED"):
            row["z3_lost"] = H._z3(ra.formula, rb.formula)
        if row["verdict"] in ("EQUIVALENT", "NARROWED"):
            row["z3_gained"] = H._z3(rb.formula, ra.formula)
        if certificates:
            claim = {"EQUIVALENT": ("equivalent", (old, new)), "BROADENED": ("subsumes", (old, new)),
                     "NARROWED": ("subsumes", (new, old))}[row["verdict"]]
            row["certificate"] = H._certificate(claim[1], claim[0], cert_seconds)
    return row


def _run(task):
    pair = task[0]
    try:
        return analyse(*task)
    except Exception as exc:  # noqa: BLE001 - a harness error is a row, never a silent gap
        return {**{k: pair[k] for k in ("commit", "time", "path", "old", "new")},
                "outcome": "harness-error", "reason": repr(exc)[:300]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("out")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--rule-seconds", type=float, default=5.0)
    ap.add_argument("--cert-seconds", type=float, default=30.0)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--no-certificates", action="store_true")
    ap.add_argument("--pairs-from", help="frozen pair list (JSONL, optionally .gz) instead of git log; rename "
                                         "detection differs between git versions")
    args = ap.parse_args()
    head = subprocess.run(["git", "-C", args.repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    code = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "--untracked-files=no", "--", "src"],
                           capture_output=True, text=True).stdout.strip()
    if args.pairs_from:
        import gzip
        opener = gzip.open if args.pairs_from.endswith(".gz") else open
        with opener(args.pairs_from, "rt") as stream:
            work = [json.loads(line) for line in stream][: args.limit]
    else:
        work = H.pairs(args.repo)[: args.limit]
    done = set()
    if os.path.exists(args.out):
        with open(args.out) as stream:
            for line in stream:
                rec = json.loads(line)
                if rec.get("kind") == "row":
                    done.add(f"{rec['old']}:{rec['new']}")
    todo = [p for p in work if _pair_key(p) not in done]
    meta = {"kind": "run", "sigma_commit": head, "ruleproof_commit": code, "ruleproof_source_modified": bool(dirty),
            "workers": args.workers, "rule_seconds": args.rule_seconds, "cert_seconds": args.cert_seconds,
            "certificates": not args.no_certificates, "pairs_total": len(work), "pairs_from": args.pairs_from or "git log", "pairs_done_before": len(done),
            "started": time.time(), "cpu_count": os.cpu_count()}
    with open(args.out, "a") as stream:
        stream.write(json.dumps(meta) + "\n")
    print(f"{len(work)} pairs, {len(done)} already done, {len(todo)} to run", flush=True)
    start = time.time()
    ctx = multiprocessing.get_context("spawn")
    with open(args.out, "a") as stream, ProcessPoolExecutor(
            args.workers, mp_context=ctx, initializer=H._init, initargs=(args.repo,)) as pool:
        futures = [pool.submit(_run, (p, args.rule_seconds, args.cert_seconds, not args.no_certificates))
                   for p in todo]
        for i, future in enumerate(as_completed(futures), 1):
            row = future.result()
            row["kind"] = "row"
            stream.write(json.dumps(row, default=str) + "\n")
            if i % 200 == 0:
                stream.flush()
                print(json.dumps({"done": len(done) + i, "total": len(work),
                                  "elapsed_s": round(time.time() - start)}), flush=True)
    with open(args.out, "a") as stream:
        stream.write(json.dumps({"kind": "end", "elapsed_s": round(time.time() - start, 1),
                                 "ruleproof_commit": code}) + "\n")
    print(f"done in {time.time() - start:.0f}s -> {args.out}")


if __name__ == "__main__":
    main()
