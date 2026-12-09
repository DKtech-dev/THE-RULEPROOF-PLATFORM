"""E4 (issue G): translation validation of pySigma's sqlite backend against the reference
semantics, on solver-generated boundary events.

For each rule that compiles in RuleProof and converts with pySigma's sqlite backend, build a
small table of boundary events:
  * a witness the rule must match              (solve Rule)
  * a witness the rule must NOT match that its
    exclusion-free shadow would match          (solve Shadow ∧ ¬Rule), and one per exclusion branch
  * for every identifier, an event matching it (solve Ident) -- exercises each search map
  * case mutations of each of the above (ASCII upper, swapcase, full Unicode upper)
Ground truth for every row is the independent reference matcher; the SQL query decides the
backend's answer. A disagreement is a concrete event on which the deployed query and the rule's
reference meaning differ. Both backend text modes are run: 'portable' (default; table declared COLLATE NOCASE as the
backend documents) and 'unicode'; 'portable_plain' omits the collation to show that contract.
Usage: exp_xcheck_sqlite.py <sigma_rules_dir> <out.json> [--workers N]"""
import sys, os, glob, json, time, argparse
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from ruleproof.xcheck import one, MODES


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root"); ap.add_argument("out"); ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    files = sorted(glob.glob(os.path.join(a.root, "**", "*.yml"), recursive=True))
    t0 = time.perf_counter()
    rows = []
    with ProcessPoolExecutor(a.workers) as ex:
        for n, res in enumerate(ex.map(one, files, chunksize=8), 1):
            rows.extend(res)
            if n % 250 == 0:
                print(f"{n}/{len(files)} {time.perf_counter() - t0:.0f}s", flush=True)
    summ = {"rules": len(rows), "wall_seconds": time.perf_counter() - t0}
    for mode, _, _ in MODES:
        tested = [r for r in rows if isinstance(r.get(mode), dict) and "disagreements" in r[mode]]
        bad = [r for r in tested if r[mode]["disagreements"]]
        summ[mode] = {"rules_tested": len(tested), "rules_with_disagreement": len(bad),
                      "boundary_events": sum(r["events"] for r in tested),
                      "disagreeing_events": sum(r[mode]["disagreements"] for r in tested)}
    summ["skipped"] = sum(1 for r in rows if "skip" in r)
    json.dump({"summary": summ, "rows": rows}, open(a.out, "w"), default=str, indent=1)
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main()
