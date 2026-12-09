"""E2 sharding: run a fixed, pre-registered subset of E2 units (least repairs) on one machine.

E2 (`exp_certify.py --mode least --order small --timeout 900 --closure --save-least`) runs its
457 units one after another. On one machine the rest of the run would take about 80 hours, so its
remaining units are split between accounts by a frozen plan
(`coordination/e2/E2_SHARD_PLAN_v1.json`). The plan lists every unit in E2's own order, with
its position and its owner. This wrapper runs `exp_certify.main` unchanged, with two changes:
- `plan` returns only the units the plan assigns to `--shard`. They keep E2's order: main's sort
  is stable, and a stable sort of an ordered subsequence keeps its order.
- every record also gets `shard`, `plan_sha256`, `host` (CPU model, cores, memory, load averages
  before and after the unit) and `code_fingerprint`. The fingerprint is the git blob or tree
  hashes of the code the result depends on. Records from different machines can be merged only
  if their fingerprints are equal (`merge_e2_shards.py` checks this).

Budgets, options and the code of the decision and the checker stay as registered. A 900 s
time-out depends on the machine, so `host` is kept with every record, and E2-ext re-runs every
time-out on a single machine with a larger budget.

  python exp_certify_shard.py --plan coordination/e2/E2_SHARD_PLAN_v1.json --shard B1 \
      --records <v3 universal_records.jsonl> --rules DIR --models DIR --out DIR/least_B1
  (it adds --mode least --timeout 900 --order small --closure --save-least OUT/saved and refuses
   any other mode, budget or order)
  --shard CAL runs the plan's calibration units: units A has already finished, re-run only to
  measure this machine's speed. They are never merged into E2's results.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)

import exp_certify as xc  # noqa: E402

FINGERPRINT_PATHS = ["src/ruleproof", "pcc", "formal/theories", "experiments/robustness",
                     "experiments/infinity/exp_certify.py", "experiments/infinity/certify.py",
                     "experiments/infinity/least_match.py"]
REGISTERED = {"--mode": "least", "--timeout": "900", "--order": "small", "--domain": "trimmed"}


def code_fingerprint():
    out = {}
    for p in FINGERPRINT_PATHS:
        r = subprocess.run(["git", "-C", ROOT, "rev-parse", f"HEAD:{p}"], capture_output=True,
                           text=True)
        out[p] = r.stdout.strip() or "missing"
    dirty = subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "--"] + FINGERPRINT_PATHS,
                           capture_output=True, text=True).stdout.strip()
    out["dirty"] = bool(dirty)
    chk = os.path.join(ROOT, "pcc", "pcc-check")
    out["pcc-check_sha256"] = (hashlib.sha256(open(chk, "rb").read()).hexdigest()
                               if os.path.exists(chk) else "missing")
    return out


def host_info():
    cpu = ""
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    mem = 0
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemTotal"):
                mem = int(line.split()[1]) // 1024
    except OSError:
        pass
    return {"cpu": cpu, "cores": os.cpu_count(), "mem_mb": mem, "python": platform.python_version(),
            "account": os.environ.get("RULEPROOF_ACCOUNT", "unset")}


def main(argv):
    def pop(flag):
        if flag not in argv:
            sys.exit(f"missing {flag}")
        i = argv.index(flag)
        v = argv[i + 1]
        del argv[i:i + 2]
        return v
    plan_path, shard = pop("--plan"), pop("--shard")
    raw = open(plan_path, "rb").read()
    plan_sha = hashlib.sha256(raw).hexdigest()
    P = json.loads(raw)
    if shard == "CAL":
        mine = {tuple(u["key"]) for u in P["calibration"]}
    else:
        mine = {tuple(u["key"]) for u in P["units"] if u["owner"] == shard}
    if not mine:
        sys.exit(f"shard {shard} has no units in {plan_path}")
    for flag, val in REGISTERED.items():
        if flag in argv and argv[argv.index(flag) + 1] != val:
            sys.exit(f"{flag} must be {val} (registered E2 setting)")
    for bad in ("--limit", "--chars"):
        if bad in argv:
            sys.exit(f"{bad} is not allowed for an E2 shard")
    out = argv[argv.index("--out") + 1]
    argv = (["--mode", "least", "--timeout", "900", "--order", "small", "--domain", "trimmed",
             "--closure"] + [a for a in argv if a != "--closure"])
    if "--save-least" not in argv:
        argv += ["--save-least", os.path.join(out, "saved")]

    fp, host = code_fingerprint(), host_info()
    if fp["dirty"]:
        sys.exit("uncommitted changes in fingerprinted code: refusing to run an E2 shard")
    plan0 = xc.plan

    def plan(path, mode):
        return [t for t in plan0(path, mode)
                if (t[0][0], t[0][1], t[1], t[2], t[3]) in mine]

    run0 = xc.run_one

    def run_one(fn, args, timeout):
        load0 = os.getloadavg()
        res = run0(fn, args, timeout)
        res.update(shard=shard, plan_sha256=plan_sha, code_fingerprint=fp,
                   host=dict(host, load_before=[round(x, 2) for x in load0],
                             load_after=[round(x, 2) for x in os.getloadavg()]))
        return res

    xc.plan = plan
    xc.run_one = run_one
    print(f"shard {shard}: {len(mine)} units; plan sha256 {plan_sha[:16]}; host {host}", flush=True)
    xc.main(argv)


if __name__ == "__main__":
    main(sys.argv[1:])
