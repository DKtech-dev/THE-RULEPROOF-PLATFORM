"""Run the oracle's SAT check over a rule corpus.

    python run_corpus.py /path/to/sigma/rules corpus-sat.json [--engine z3] [--timeout 5] [--procs 2]

Each rule is processed in one of at most `--procs` worker processes, with a per-query solver
timeout (`--timeout`), an address-space limit, and a hard wall-clock guard that kills and
restarts a worker stuck in native solver code (that rule is then reported as `unknown`).
"""

import argparse
import collections
import json
import multiprocessing as mp
import os
import platform
import resource
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HARD_FACTOR = 6  # hard guard = timeout * HARD_FACTOR + 20 s


def worker(conn, engines, timeout, mem_gb, enum_time):
    resource.setrlimit(resource.RLIMIT_AS, (mem_gb << 30, mem_gb << 30))
    from sigmaoracle import enumerate as _en
    _en.TIME_BUDGET_S = enum_time
    from sigmaoracle.decide import check_sat
    from sigmaoracle.rule import load_rule
    from sigmaoracle.casefold import fold_cp
    fold_cp(0)  # build table before timing
    while True:
        path = conn.recv()
        if path is None:
            return
        t0 = time.monotonic()
        try:
            r = load_rule(path)
            out = check_sat(r, engines, timeout)
            rec = {"status": out["status"], "reasons": out.get("reasons", []),
                   "witness": out.get("witness"),
                   "unsupported_kind": r.unsupported_kind, "notes": r.notes}
            res = out.get("result")
            if res:
                rec["per_engine"] = {e: {"status": x["status"], "time_s": x.get("time_s"),
                                         "reasons": x.get("reasons", [])}
                                     for e, x in res["per_engine"].items()}
        except MemoryError:
            rec = {"status": "unknown", "reasons": ["memory limit"]}
        except Exception as e:  # never silently decide on an internal error
            rec = {"status": "error", "reasons": [f"{type(e).__name__}: {e}"]}
        rec["time_s"] = round(time.monotonic() - t0, 3)
        conn.send(rec)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("out")
    ap.add_argument("--engine", default="z3")
    ap.add_argument("--timeout", type=float, default=5.0)
    ap.add_argument("--procs", type=int, default=2)
    ap.add_argument("--mem-gb", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--paths-file", default=None, help="only these rule paths (one per line)")
    ap.add_argument("--enum-time", type=float, default=10.0, help="enumerator time budget (s)")
    a = ap.parse_args()
    engines = tuple(a.engine.split(","))
    paths = sorted(os.path.join(dp, f) for dp, _, fs in os.walk(a.root) for f in fs
                   if f.endswith((".yml", ".yaml")))
    if a.paths_file:
        keep = {os.path.abspath(x.strip()) for x in open(a.paths_file) if x.strip()}
        paths = [p for p in paths if os.path.abspath(p) in keep]
    if a.limit:
        paths = paths[:a.limit]
    hard = a.timeout * HARD_FACTOR * len(engines) + 20
    ctx = mp.get_context("spawn")

    def spawn():
        parent, child = ctx.Pipe()
        p = ctx.Process(target=worker, args=(child, engines, a.timeout, a.mem_gb, a.enum_time), daemon=True)
        p.start()
        return [p, parent, None, 0.0]

    workers = [spawn() for _ in range(a.procs)]
    results = {}
    todo = list(paths)
    t_start = time.monotonic()
    last_report = 0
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
            if conn.poll(0.02):
                try:
                    results[cur] = conn.recv()
                except (EOFError, OSError):
                    results[cur] = {"status": "unknown", "reasons": ["worker died"]}
                    p.kill()
                    workers[i] = spawn()
                    continue
                w[2] = None
            elif not p.is_alive() or time.monotonic() - started > hard:
                results[cur] = {"status": "unknown",
                                "reasons": ["hard wall-clock guard / worker died"],
                                "time_s": round(time.monotonic() - started, 3)}
                p.kill()
                p.join()
                workers[i] = spawn()
        done = len(results)
        if done and done % 200 == 0 and done != last_report:
            last_report = done
            print(f"{done}/{len(paths)} {time.monotonic() - t_start:.0f}s", file=sys.stderr, flush=True)
    for w in workers:
        if w[0].is_alive():
            w[1].send(None)
            w[0].join(5)

    rows = []
    for pth in paths:
        rec = dict(results[pth])
        rec["path"] = os.path.relpath(pth, a.root)
        rows.append(rec)
    by_status = collections.Counter(r["status"] for r in rows)
    unsup = collections.Counter(r["reasons"][0] if r["reasons"] else "?" for r in rows
                                if r["status"] == "unsupported")
    unknown = collections.Counter((r["reasons"][0] if r["reasons"] else "?")[:120] for r in rows
                                  if r["status"] == "unknown")
    try:
        commit = subprocess.run(["git", "-C", a.root, "rev-parse", "HEAD"], capture_output=True,
                                text=True).stdout.strip() or None
    except Exception:
        commit = None
    import unicodedata
    summary = {
        "rules": len(rows),
        "in_supported_domain": sum(1 for r in rows if r["status"] in ("sat", "unsat", "unknown")
                                   and r.get("unsupported_kind") is None
                                   and r["status"] != "unsupported"),
        "by_status": dict(by_status),
        "unsupported_reasons": dict(unsup.most_common()),
        "unknown_reasons": dict(unknown.most_common()),
        "wall_s": round(time.monotonic() - t_start, 1),
    }
    out = {"meta": {"root": a.root, "corpus_commit": commit, "engines": list(engines),
                    "timeout_s_per_query": a.timeout, "procs": a.procs,
                    "enum_time_budget_s": a.enum_time if "enum" in engines else None,
                    "python": platform.python_version(), "unicode": unicodedata.unidata_version},
           "summary": summary, "rules": rows}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
