"""E2-R: least repairs under attacker scope (ii) on a uniform random sample (account C; R-C-4).

internal review 1 (W2.5, W7) asks for scope-(ii) repairs on an unbiased sample instead of E2's
`--order small`. This wrapper runs exp_certify.main with E2's registered settings unchanged
(--mode least --domain trimmed --timeout 900 --closure --save-least, 5 GiB memory) except the
attacker scope: certify.stage_sfts is called with tool=None (first token unrestricted, as in
E1-ii and E10), so tau+, the least repair, the closure check (E3) and the hardened comparison
are all under scope (ii).

Population (trimmed domain): every v3 unit with verdict EVADABLE (scope (i)) plus the E10
flips (ROBUST under (i), EVADABLE_CONFIRMED under (ii)) given by --flips. A scope-(i) EVADABLE
unit is EVADABLE under (ii) because tau_i <= tau_ii (premise checked per (tool, profile) by
e2ii_premise.py before the run). Units that are UNDETERMINED, TIMEOUT or ERROR under (i) are not
known to be EVADABLE under (ii) and are outside the population (counted and reported).

Order: ascending u(k) = int(sha256("E2-R/v1/" + json.dumps(key)), 16) / 2**256, so the set of
units attempted before the stop is a uniform random sample without replacement of the
population. No unit is started after --stop-at (ISO UTC); a unit already running finishes.

The hardened comparison uses the v3 hardening (constructed against scope (i)); it is reported
as "v3 hardening vs scope-(ii) least" and never pooled with E2's H4/H5.

  python exp_certify_e2r.py population --records V3.jsonl --flips FLIPS.jsonl --out POP.jsonl
  python exp_certify_e2r.py run --population POP.jsonl --stop-at 2026-12-11T06:00:00Z \
      [--part 0|1] --records V3.jsonl --rules DIR --models DIR --out DIR/e2r

--part (R-C-4 amendment A2, two hosts): run only the units whose parity
int(sha256("E2-ext/part/v1/" + json.dumps(key)), 16) % 2 equals PART (C: 0, B: 1), still in
ascending rank. Every record carries its parity and the UTC start and end time of the unit, so
the primary sample (ranks below u*) and any memory-guard pause overlapping a unit can be
reconstructed.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import certify  # noqa: E402
import exp_certify as xc  # noqa: E402
from exp_certify_ext import part_of  # noqa: E402  (the E2-ext parity, salt "E2-ext/part/v1/")
from exp_certify_shard import code_fingerprint, host_info  # noqa: E402

SALT = "E2-R/v1/"
BUDGET = "900"


def rank(key):
    return int(hashlib.sha256((SALT + json.dumps(list(key))).encode()).hexdigest(), 16) / 2 ** 256


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def population(records, flips, out):
    """Write the ranked population (one JSON line per unit: key, stratum, u) and print counts."""
    units, other = {}, {}
    for line in open(records, encoding="utf-8"):
        r = json.loads(line)
        for pr in r.get("profiles", []):
            d = pr.get("trimmed") or {}
            k = (r["rule"], r["title"], r["tool"], pr["profile"], "trimmed")
            if d.get("verdict") == "EVADABLE":
                units[k] = "v3 EVADABLE"
            else:
                other[k] = d.get("verdict")
    nflip = 0
    for line in open(flips, encoding="utf-8"):
        k = tuple(json.loads(line))
        if k[4] != "trimmed" or other.get(k) != "ROBUST":
            sys.exit(f"E2-R: flip unit is not a trimmed v3 ROBUST unit: {k[2:]}")
        units[k] = "E10 flip"
        nflip += 1
    excl = {}
    for k, v in other.items():
        if k not in units and v != "ROBUST":
            excl[v] = excl.get(v, 0) + 1
    with open(out, "w", encoding="utf-8") as fh:
        for i, k in enumerate(sorted(units, key=rank)):
            fh.write(json.dumps({"key": list(k), "stratum": units[k], "u": rank(k),
                                 "rank_index": i}) + "\n")
    print(json.dumps({"population": len(units), "v3_evadable": len(units) - nflip,
                      "e10_flips": nflip, "excluded_not_known_evadable": excl,
                      "records_sha256": sha256_file(records), "flips_sha256": sha256_file(flips),
                      "population_sha256": sha256_file(out)}))


def run(argv):
    i = argv.index("--population")
    pop_path = argv[i + 1]
    del argv[i:i + 2]
    i = argv.index("--stop-at")
    stop = datetime.datetime.fromisoformat(argv[i + 1].replace("Z", "+00:00"))
    del argv[i:i + 2]
    part = None
    if "--part" in argv:
        i = argv.index("--part")
        part = int(argv[i + 1])
        if part not in (0, 1):
            sys.exit("E2-R: --part must be 0 or 1")
        del argv[i:i + 2]
    for flag in ("--mode", "--domain", "--timeout", "--order", "--limit", "--chars", "--closure",
                 "--save-least"):
        if flag in argv:
            sys.exit(f"E2-R: {flag} is fixed by the registration (R-C-4)")
    out = argv[argv.index("--out") + 1]
    pop_all = [json.loads(line) for line in open(pop_path, encoding="utf-8")]
    meta = {tuple(p["key"]): p for p in pop_all}
    pop = [p for p in pop_all if part is None or part_of(tuple(p["key"])) == part]
    pop_sha = sha256_file(pop_path)
    fp, host = code_fingerprint(), host_info()
    if fp["dirty"]:
        sys.exit("uncommitted changes in fingerprinted code: refusing to run E2-R")

    hyaml = {}
    for line in open(argv[argv.index("--records") + 1], encoding="utf-8"):
        r = json.loads(line)
        hyaml[(r["rule"], r["title"], r["tool"])] = (r.get("hardening") or {}).get("yaml")

    def plan(path, mode):
        return [((p["key"][0], p["key"][1]), p["key"][2], p["key"][3], p["key"][4],
                 hyaml.get((p["key"][0], p["key"][1], p["key"][2])), (0, 0)) for p in pop]

    stage0 = certify.stage_sfts

    def stage_sfts_scope2(profile, tool, domain):
        return stage0(profile, None, domain)

    run0 = xc.run_one

    def run_one(fn, args, timeout):
        if datetime.datetime.now(datetime.timezone.utc) >= stop:
            print(f"E2-R: stop time {stop.isoformat()} reached; no further unit started",
                  flush=True)
            raise SystemExit(0)
        key, tool, pidx, dom = args[0], args[1], args[2], args[3]
        k = (key[0], key[1], tool, pidx, dom)
        load0 = os.getloadavg()
        t_start = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        res = run0(fn, args, timeout)
        t_end = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        m = meta[k]
        res.update(experiment="E2-R", scope="ii (first token unrestricted)",
                   e2r={"u": m["u"], "rank_index": m["rank_index"], "stratum": m["stratum"],
                        "population_sha256": pop_sha, "budget_s": int(BUDGET),
                        "part": part_of(k), "part_run": part, "start_utc": t_start,
                        "end_utc": t_end},
                   hardened_comparison="v3 hardening (scope i) vs scope-(ii) least",
                   code_fingerprint=fp,
                   host=dict(host, load_before=[round(x, 2) for x in load0],
                             load_after=[round(x, 2) for x in os.getloadavg()]))
        return res

    xc.plan = plan
    xc.run_one = run_one
    certify.stage_sfts = stage_sfts_scope2
    print(f"E2-R: population {len(pop_all)} (sha256 {pop_sha[:12]}), this run {len(pop)} "
          f"(part {part}), stop at {stop.isoformat()}; "
          f"host {host}", flush=True)
    xc.main(["--mode", "least", "--domain", "trimmed", "--timeout", BUDGET, "--order", "record",
             "--closure", "--save-least", os.path.join(out, "saved")] + argv)


def main(argv):
    if argv and argv[0] == "population":
        import argparse
        ap = argparse.ArgumentParser()
        ap.add_argument("--records", required=True)
        ap.add_argument("--flips", required=True)
        ap.add_argument("--out", required=True)
        a = ap.parse_args(argv[1:])
        population(a.records, a.flips, a.out)
    elif argv and argv[0] == "run":
        run(argv[1:])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
