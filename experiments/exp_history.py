"""E10: semantic review of SigmaHQ's own rule history.

Every non-merge commit that modified (or renamed and modified) a rule file is a real rule
change. For each distinct (old blob, new blob) pair this experiment records:

  baseline B1   textual change (every pair; what a plain diff review sees)
  baseline B2   structural change: parsed `detection` or `logsource` differ (metadata-only
                edits are filtered out, as an attentive reviewer would)
  baseline B3   pySigma SQLite conversion of both versions; identical queries mean the backend
                treats the change as a no-op
  RuleProof     `diff` verdict: EQUIVALENT, BROADENED, NARROWED, CHANGED or UNDETERMINED, with
                replayed witnesses for every lost or new match
  oracles       Z3 string-theory check of each UNSAT direction (shares the compiled formula,
                not the solver), and an exported certificate checked by the separate verifier
                (shares neither compiler nor solver)

Usage: exp_history.py <sigma_repo> <out.json> [--workers 4] [--rule-seconds 5] [--limit N]
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import multiprocessing
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, os.path.join(HERE, "..", "tests"))

RAW = re.compile(r"^:(\d+) (\d+) ([0-9a-f]{40}) ([0-9a-f]{40}) (M|R\d+)\t([^\t]+)(?:\t([^\t]+))?$")
_W = {}


def pairs(repo):
    log = subprocess.run(
        ["git", "-C", repo, "log", "--no-merges", "--format=@@%H%x09%ct%x09%s", "--raw", "--no-abbrev",
         "-M", "--", ":(glob)rules*/**", ":(glob)deprecated/**"],
        check=True, capture_output=True, text=True, errors="replace").stdout
    seen, out, commit = set(), [], None
    for line in log.splitlines():
        if line.startswith("@@"):
            sha, ts, subject = (line[2:].split("\t", 2) + [""])[:3]
            commit = {"commit": sha, "time": int(ts), "subject": subject}
            continue
        m = RAW.match(line)
        if not m or commit is None:
            continue
        mode_a, mode_b, old, new, status, path_a, path_b = m.groups()
        path_b = path_b or path_a
        if mode_a != "100644" or mode_b != "100644" or not path_b.endswith((".yml", ".yaml")):
            continue
        if (old, new) in seen:
            continue
        seen.add((old, new))
        out.append(dict(commit, old=old, new=new, path=path_b, renamed=status.startswith("R")))
    return out


def _init(repo):
    _W["git"] = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE)


def _blob(oid):
    proc = _W["git"]
    proc.stdin.write(oid.encode() + b"\n")
    proc.stdin.flush()
    header = proc.stdout.readline().split()
    if len(header) != 3:
        raise ValueError("missing blob")
    data = proc.stdout.read(int(header[2]))
    proc.stdout.read(1)
    return data


def _queries(text):
    from sigma.collection import SigmaCollection
    from sigma.backends.sqlite import sqliteBackend
    try:
        queries = sqliteBackend().convert(SigmaCollection.from_yaml(text))
    except Exception as exc:  # noqa: BLE001 - conversion failure is a baseline outcome
        return {"error": type(exc).__name__}
    # pySigma returns no query for some older rules; two empty lists are not "the same query"
    return queries if queries else {"error": "no query"}


def _z3(formula_a, formula_b):
    """Z3 status of a ∧ ¬b: 'unsat', 'sat', 'unknown' or 'n/a' (unsupported atom kinds)."""
    from ruleproof.logic import And, Not
    try:
        import z3_oracle
        return z3_oracle.z3_status(And(formula_a, Not(formula_b)), timeout_ms=20000)
    except NotImplementedError:
        return "n/a"
    except Exception as exc:  # noqa: BLE001
        return f"error:{type(exc).__name__}"


def _certificate(texts, claim, seconds):
    from ruleproof import certificate as CERT
    from ruleproof.limits import WallTimeout, wall_limit
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for i, data in enumerate(texts):
            path = os.path.join(tmp, f"r{i}.yml")
            with open(path, "wb") as stream:
                stream.write(data)
            paths.append(path)
        start = time.perf_counter()
        try:
            with wall_limit(seconds):
                proof = CERT.certify(paths, claim)
                payload = CERT.serialize(proof)
        except WallTimeout:
            return {"certified": False, "reason": "timeout", "certify_s": round(time.perf_counter() - start, 4)}
        except (CERT.CertificateError, RecursionError) as exc:
            return {"certified": False, "reason": str(exc)[:120], "certify_s": round(time.perf_counter() - start, 4)}
        made = time.perf_counter() - start
        start = time.perf_counter()
        try:
            with wall_limit(max(seconds, 60)):
                CERT.verify(json.loads(payload), paths, claim=claim)
            ok = True
        except WallTimeout:
            ok = "verification timeout"
        except CERT.CertificateError as exc:
            ok = f"rejected: {exc}"
        return {"certified": True, "verified": ok, "schema": proof["schema"], "bytes": len(payload),
                "certify_s": round(made, 4), "verify_s": round(time.perf_counter() - start, 4)}


def analyse(pair, seconds, cert_seconds=30.0):
    from ruleproof import analyses as A, clear_caches
    from ruleproof.limits import WallTimeout, wall_limit
    from ruleproof.sigma import compile_rule, load_yaml_docs
    clear_caches()
    row = {k: pair[k] for k in ("commit", "time", "subject", "path", "renamed", "old", "new")}
    try:
        old, new = _blob(pair["old"]), _blob(pair["new"])
        docs = [load_yaml_docs(old.decode("utf-8")), load_yaml_docs(new.decode("utf-8"))]
    except Exception as exc:  # noqa: BLE001
        row["outcome"] = "unparsable"
        row["reason"] = type(exc).__name__
        return row
    if any(len(d) != 1 or not isinstance(d[0], dict) for d in docs):
        row["outcome"] = "multi-document"
        return row
    a, b = docs[0][0], docs[1][0]
    if a.get("detection") == b.get("detection") and a.get("logsource") == b.get("logsource"):
        row["outcome"] = "metadata-only"
        return row
    row["outcome"] = "detection-changed"
    row["logsource_changed"] = a.get("logsource") != b.get("logsource")
    qa, qb = _queries(old.decode("utf-8")), _queries(new.decode("utf-8"))
    row["pysigma"] = ("error" if isinstance(qa, dict) or isinstance(qb, dict)
                      else "same-query" if qa == qb else "different-query")
    start = time.perf_counter()
    ra, rb = compile_rule(a, pair["path"]), compile_rule(b, pair["path"])
    try:
        with wall_limit(seconds) as deadline:
            result = A.diff(ra, rb, {"deadline": deadline})
        row["verdict"] = result["verdict"]
        for key in ("lost_detections", "new_matches"):
            part = result[key]
            row[key] = {"status": part["status"], "witness_confirmed": part.get("witness_confirmed", False)}
            if part["status"] not in ("SAT", "UNSAT"):
                row[key]["reasons"] = part.get("reasons", [])[:2]
    except WallTimeout:
        row["verdict"] = "UNDETERMINED"
        row["timeout"] = True
    row["seconds"] = round(time.perf_counter() - start, 4)
    if row["verdict"] in ("EQUIVALENT", "BROADENED", "NARROWED"):
        if row["verdict"] in ("EQUIVALENT", "BROADENED"):
            row["z3_lost"] = _z3(ra.formula, rb.formula)
        if row["verdict"] in ("EQUIVALENT", "NARROWED"):
            row["z3_gained"] = _z3(rb.formula, ra.formula)
        claim = {"EQUIVALENT": ("equivalent", (old, new)), "BROADENED": ("subsumes", (old, new)),
                 "NARROWED": ("subsumes", (new, old))}[row["verdict"]]
        row["certificate"] = _certificate(claim[1], claim[0], cert_seconds)
    return row


def _run(task):
    return analyse(*task)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("out")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--rule-seconds", type=float, default=5.0)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--cert-seconds", type=float, default=30.0)
    args = ap.parse_args()
    head = subprocess.run(["git", "-C", args.repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    code = subprocess.run(["git", "-C", HERE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "-C", HERE, "status", "--porcelain", "--untracked-files=no", "--", "../src"],
                                capture_output=True, text=True).stdout.strip())
    work = pairs(args.repo)[: args.limit]
    print(f"{len(work)} distinct rule-change pairs at {head}", flush=True)
    rows, start = [], time.time()
    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(args.workers, mp_context=ctx, initializer=_init, initargs=(args.repo,)) as pool:
        futures = [pool.submit(_run, (pair, args.rule_seconds, args.cert_seconds)) for pair in work]
        for i, future in enumerate(as_completed(futures), 1):
            try:
                rows.append(future.result())
            except Exception as exc:  # noqa: BLE001 - recorded, never hidden
                rows.append({"outcome": "harness-error", "reason": repr(exc)[:200]})
            if i % 2000 == 0:
                print(f"{i}/{len(work)} in {time.time() - start:.0f}s", flush=True)
    rows.sort(key=lambda r: (r.get("time", 0), r.get("path", "")))
    with open(args.out, "w") as stream:
        json.dump({"sigma_commit": head, "rule_seconds": args.rule_seconds, "cert_seconds": args.cert_seconds,
                   "ruleproof_commit": code, "ruleproof_source_modified": dirty, "workers": args.workers,
                   "elapsed_s": round(time.time() - start, 1), "rows": rows}, stream)
    print(f"done in {time.time() - start:.0f}s -> {args.out}")


if __name__ == "__main__":
    main()
