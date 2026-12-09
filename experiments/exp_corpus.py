"""E1: whole-corpus run over SigmaHQ rules: compile coverage, satisfiability, exclusion audit.
Usage: python exp_corpus.py <sigma_rules_dir> <out.json> [--workers N]"""
import sys, os, glob, json, time, argparse, resource, signal
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from ruleproof.sigma import load_rules
from ruleproof import analyses as A
from ruleproof.logic import atoms
from ruleproof import clear_caches


RULE_SECONDS = 30   # wall-clock cap per rule; a capped rule is reported as TIMEOUT (never as a verdict)


class _Timeout(Exception):
    pass


def _alarm(*_):
    raise _Timeout()


def _configure(seconds):
    global RULE_SECONDS
    RULE_SECONDS = seconds


def one(path):
    signal.signal(signal.SIGALRM, _alarm)
    out = []
    t0 = time.perf_counter()
    for r in load_rules(path):
        source = r.logsource if isinstance(r.logsource, dict) else {}
        row = {"path": path, "id": r.rid, "title": r.title, "ok": r.ok, "error": r.error,
               "product": source.get("product", ""),
               "category": source.get("category") or source.get("service", "")}
        if r.ok:
          t1 = time.perf_counter()
          signal.alarm(RULE_SECONDS)
          try:
            kinds = {}
            for a in atoms(r.formula):
                kinds[a.kind] = kinds.get(a.kind, 0) + 1
            row["atom_kinds"] = kinds
            row["unsup_reasons"] = sorted({str(a.payload) for a in atoms(r.formula) if a.kind == "unsup"})
            c = A.check(r)
            row["satisfiable"] = c["rule_satisfiable"]["status"]
            row["sat_witness_confirmed"] = c["rule_satisfiable"].get("witness_confirmed")
            row["dead_identifiers"] = c["unsatisfiable_identifiers"]
            e = A.exclusions(r)
            row["exclusion_verdict"] = e["verdict"]
            row["branches"] = e.get("branches", [])
          except _Timeout:
            row["timeout"] = True
            row.setdefault("satisfiable", "TIMEOUT")
            row.setdefault("exclusion_verdict", "TIMEOUT")
          finally:
            signal.alarm(0)
          row["seconds_rule"] = time.perf_counter() - t1
          row["rss_kb_after"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
          clear_caches()            # bound memory between rules (results never depend on caches)
        out.append(row)
    dt = time.perf_counter() - t0
    for row in out:
        row["seconds_file"] = dt
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root"); ap.add_argument("out"); ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--rule-seconds", type=int, default=RULE_SECONDS)
    a = ap.parse_args()
    if a.rule_seconds < 1:
        ap.error("--rule-seconds must be positive")
    files = sorted(glob.glob(os.path.join(a.root, "**", "*.yml"), recursive=True))
    t0 = time.perf_counter()
    rows = []
    with ProcessPoolExecutor(a.workers, initializer=_configure, initargs=(a.rule_seconds,)) as ex:
        for n, res in enumerate(ex.map(one, files, chunksize=8), 1):
            rows.extend(res)
            if n % 250 == 0:
                print(f"{n}/{len(files)} files {time.perf_counter() - t0:.0f}s", flush=True)
    wall = time.perf_counter() - t0
    peak_children = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    json.dump({"files": len(files), "rules": len(rows), "wall_seconds": wall, "workers": a.workers,
               "rule_seconds": a.rule_seconds,
               "peak_rss_kb_largest_worker": peak_children, "rows": rows}, open(a.out, "w"), default=str)
    print(f"files={len(files)} rules={len(rows)} wall={wall:.1f}s peak_worker_rss={peak_children/1024:.0f}MB")


if __name__ == "__main__":
    main()
