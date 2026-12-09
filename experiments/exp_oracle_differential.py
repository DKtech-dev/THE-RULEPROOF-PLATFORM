#!/usr/bin/env python3
"""Differential test: RuleProof vs the separately written oracle (independent/oracle, sigmaoracle).

    diff_oracle.py corpus SIGMA_REPO ORACLE_JSON... OUT.json
        RuleProof `check` satisfiability on every corpus rule vs the oracle corpus runs.
    diff_oracle.py history SIGMA_REPO E10_ROWS.jsonl OUT.jsonl [--procs N] [--timeout S] [--limit N]
        Single-document detection edits of an E10 (1.0.0rc3) run: RuleProof's two subsumption
        directions (logsource ignored, so the detection logic is compared) vs the oracle's
        A_and_not_B / B_and_not_A queries. Every witness of each side is replayed through the
        OTHER side's matcher. Resumable (skips (commit, path) already in OUT).

A disagreement is SAT on one side and UNSAT on the other, or a witness the other matcher rejects.
It is investigated by semantics, never settled by vote. Undecided on one side is coverage, not
disagreement.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import resource
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "independent", "oracle"))
sys.path.insert(0, os.path.join(ROOT, "src"))


def _rp_status(r):
    return r.status  # "SAT" | "UNSAT" | "UNKNOWN"


def _norm(s):
    return {"sat": "SAT", "unsat": "UNSAT"}.get(s, "UNDECIDED") if s else "UNDECIDED"


# ---------------------------------------------------------------------------------- history
def _pair_worker(conn, repo, timeout, mem_gb):
    resource.setrlimit(resource.RLIMIT_AS, (mem_gb << 30, mem_gb << 30))
    from sigmaoracle.decide import relation
    from sigmaoracle.rule import load_rule_text
    from sigmaoracle.matcher import match as o_match
    from sigmaoracle.casefold import fold_cp
    from ruleproof import analyses as A, matcher as M, clear_caches
    from ruleproof.limits import WallTimeout, wall_limit
    from ruleproof.sigma import compile_rule, load_yaml_docs
    fold_cp(0)
    git = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE,
                           stdout=subprocess.PIPE)

    def blob(oid):
        git.stdin.write(oid.encode() + b"\n")
        git.stdin.flush()
        header = git.stdout.readline().split()
        data = git.stdout.read(int(header[2]))
        git.stdout.read(1)
        return data.decode("utf-8")

    def o_replay(ra, rb, w, want):
        try:
            got = (o_match(ra, w), o_match(rb, w))
        except Exception as e:  # noqa: BLE001
            return f"error {type(e).__name__}"
        if None in got:
            return "undecided"
        return "ok" if got == want else f"rejected {got}"

    def rp_replay(da, db, w, want):
        got = (M.evaluate(da, w), M.evaluate(db, w))
        if None in got:
            return "undecided"
        return "ok" if got == want else f"rejected {got}"

    while True:
        task = conn.recv()
        if task is None:
            return
        t0 = time.monotonic()
        rec = {"commit": task["commit"], "path": task["path"]}
        try:
            ta, tb = blob(task["old"]), blob(task["new"])
            # RuleProof
            clear_caches()
            da, db = load_yaml_docs(ta)[0], load_yaml_docs(tb)[0]
            pa, pb = compile_rule(da, task["path"]), compile_rule(db, task["path"])
            rp = {}
            if pa.ok and pb.ok:
                try:
                    with wall_limit(timeout * 2) as deadline:
                        cfg = {"deadline": deadline}
                        lost = A.subsumes(pa, pb, cfg, ignore_scope=True)
                        gained = A.subsumes(pb, pa, cfg, ignore_scope=True)
                    rp = {"A_and_not_B": (lost.status, lost.witness),
                          "B_and_not_A": (gained.status, gained.witness)}
                except WallTimeout:
                    rp = {}
            rec["rp_error"] = [pa.error, pb.error] if not (pa.ok and pb.ok) else None
            # oracle
            ra, rb = load_rule_text(ta, task["path"]), load_rule_text(tb, task["path"])
            orel = relation(ra, rb, ("z3",), timeout)
            rec["oracle_status"] = orel["status"]
            if orel["status"] == "unsupported":
                rec["oracle_reasons"] = orel.get("reasons")
            dirs = orel.get("directions") or {}
            rec["dirs"] = {}
            for key, want in (("A_and_not_B", (True, False)), ("B_and_not_A", (False, True))):
                rs, rw = rp.get(key, ("UNDECIDED", None))
                rs = rs if rs in ("SAT", "UNSAT") else "UNDECIDED"
                od = dirs.get(key) or {}
                os_ = _norm(od.get("status"))
                d = {"rp": rs, "oracle": os_}
                if rs == "SAT" and rw is not None:
                    d["rp_witness_in_oracle"] = o_replay(ra, rb, rw, want)
                if os_ == "SAT" and od.get("witness") is not None:
                    d["oracle_witness_in_rp"] = rp_replay(da, db, od["witness"], want)
                if {rs, os_} == {"SAT", "UNSAT"}:
                    d["clash"] = True
                    d["rp_witness"], d["oracle_witness"] = rw, od.get("witness")
                rec["dirs"][key] = d
        except MemoryError:
            rec["error"] = "memory limit"
        except Exception as e:  # noqa: BLE001 - recorded, never hidden
            rec["error"] = f"{type(e).__name__}: {str(e)[:200]}"
        rec["time_s"] = round(time.monotonic() - t0, 3)
        conn.send(rec)


def history(a):
    rows = [json.loads(l) for l in open(a.rows)]
    pairs = [r for r in rows if r.get("kind") == "row" and r.get("outcome") == "detection-changed"
             and not r.get("multi_document")]
    done = set()
    if os.path.exists(a.out):
        done = {(r["commit"], r["path"]) for r in map(json.loads, open(a.out))}
    if a.only:
        keep = {(r["commit"], r["path"]) for r in map(json.loads, open(a.only))}
        pairs = [p for p in pairs if (p["commit"], p["path"]) in keep]
    todo = [p for p in pairs if (p["commit"], p["path"]) not in done]
    if a.limit:
        todo = todo[:a.limit]
    print(f"{len(pairs)} single-document detection edits; {len(done)} done; {len(todo)} to run",
          file=sys.stderr)
    ctx = mp.get_context("spawn")
    hard = a.timeout * 5 * 2 + a.timeout * 4 + 30

    def spawn():
        parent, child = ctx.Pipe()
        p = ctx.Process(target=_pair_worker, args=(child, a.repo, a.timeout, a.mem_gb), daemon=True)
        p.start()
        return [p, parent, None, 0.0]

    workers = [spawn() for _ in range(a.procs)]
    t0, n = time.monotonic(), 0
    with open(a.out, "a") as out:
        while todo or any(w[2] for w in workers):
            for i, w in enumerate(workers):
                p, conn, cur, started = w
                if cur is None and todo:
                    w[2] = todo.pop(0)
                    w[3] = time.monotonic()
                    conn.send(w[2])
                    continue
                if cur is None:
                    continue
                rec = None
                if conn.poll(0.01):
                    try:
                        rec = conn.recv()
                    except (EOFError, OSError):
                        rec = {"commit": cur["commit"], "path": cur["path"], "error": "worker died"}
                        p.kill()
                        workers[i] = spawn()
                elif not p.is_alive() or time.monotonic() - started > hard:
                    rec = {"commit": cur["commit"], "path": cur["path"], "error": "hard wall-clock guard"}
                    p.kill()
                    p.join()
                    workers[i] = spawn()
                if rec is not None:
                    out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    out.flush()
                    if workers[i] is w:
                        w[2] = None
                    n += 1
                    if n % 500 == 0:
                        print(f"{n} {time.monotonic() - t0:.0f}s", file=sys.stderr, flush=True)
    for w in workers:
        if w[0].is_alive():
            w[1].send(None)
            w[0].join(5)


# ---------------------------------------------------------------------------------- corpus
def corpus(a):
    from ruleproof.analyses import check
    from ruleproof.limits import WallTimeout, wall_limit
    from ruleproof.sigma import load_rules
    oracle = []
    for path in a.oracle:
        oracle.append({r["path"]: r for r in json.load(open(path))["rules"]})
    out, counts = {}, {}
    for rel in sorted(oracle[0]):
        rules = load_rules(os.path.join(a.repo, "rules", rel))
        if len(rules) != 1:
            rp = "UNDECIDED"
        else:
            try:
                with wall_limit(10) as deadline:
                    res = check(rules[0], {"deadline": deadline})["rule_satisfiable"]
                rp = res["status"] if res["status"] in ("SAT", "UNSAT") else "UNDECIDED"
            except WallTimeout:
                rp = "UNDECIDED"
        ost = [_norm(o[rel]["status"]) for o in oracle]
        osum = "SAT" if "SAT" in ost else "UNSAT" if "UNSAT" in ost else "UNDECIDED"
        key = f"rp={rp} oracle={osum}"
        counts[key] = counts.get(key, 0) + 1
        if {rp, osum} == {"SAT", "UNSAT"} or ("SAT" in ost and "UNSAT" in ost):
            out[rel] = {"rp": rp, "oracle": ost}
        elif rp != osum:
            out[rel] = {"rp": rp, "oracle": ost,
                        "oracle_reasons": [o[rel].get("reasons") for o in oracle]}
    res = {"rules": len(oracle[0]), "counts": counts,
           "clashes": {k: v for k, v in out.items() if {v["rp"], *v["oracle"]} >= {"SAT", "UNSAT"}},
           "coverage_differences": {k: v for k, v in out.items()
                                    if not {v["rp"], *v["oracle"]} >= {"SAT", "UNSAT"}}}
    json.dump(res, open(a.out, "w"), indent=1, ensure_ascii=False)
    print(json.dumps(counts, indent=1))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("corpus")
    c.add_argument("repo")
    c.add_argument("oracle", nargs="+")
    c.add_argument("out")
    h = sub.add_parser("history")
    h.add_argument("repo")
    h.add_argument("rows")
    h.add_argument("out")
    h.add_argument("--procs", type=int, default=4)
    h.add_argument("--timeout", type=float, default=5.0)
    h.add_argument("--mem-gb", type=int, default=3)
    h.add_argument("--limit", type=int, default=0)
    h.add_argument("--only", help="JSONL of {commit, path}: run just these pairs")
    a = ap.parse_args()
    (corpus if a.cmd == "corpus" else history)(a)


if __name__ == "__main__":
    main()
