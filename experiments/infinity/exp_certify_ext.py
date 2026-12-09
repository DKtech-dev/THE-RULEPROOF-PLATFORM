"""E2-ext: re-run E2 time-outs with a larger budget on one host (account C, WS-C2; R-C-1).

Wraps exp_certify.main exactly as exp_certify_shard.py does, with E2's registered settings
(--mode least --domain trimmed --closure --save-least) and only the time budget changed, to
1800 s. The memory limit is unchanged (exp_certify.MEMORY, 5 GiB).

Units are the E2 records with error == "timeout" in the record files given by --from (A's
records, shard records, or the merged file), in ascending rank
  u(k) = int(sha256("E2-ext/v1/" + json.dumps(key)), 16) / 2**256,
restricted to this process's part: int(sha256("E2-ext/part/v1/" + json.dumps(key)), 16) % 2.
The rank is a hash of the key, so any set {u < u*} is a uniform Bernoulli sample of the
time-outs (registration R-C-1). Re-running the command resumes (finished keys are skipped) and
picks up time-outs from newly arrived records.

Every record also carries `e2ext` (u, part, budget, the original record's host label and the
source file) plus `code_fingerprint` and `host` with load before and after, as shard records do.

  python exp_certify_ext.py --from A=a.jsonl --from C1=c1.jsonl ... --part 0 \
      --records V3.jsonl --rules DIR --models DIR --out DIR/e2ext_p0
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import exp_certify as xc  # noqa: E402
from exp_certify_shard import code_fingerprint, host_info  # noqa: E402

BUDGET = "1800"


def rank(key):
    return int(hashlib.sha256(("E2-ext/v1/" + json.dumps(list(key))).encode()).hexdigest(), 16) / 2 ** 256


def part_of(key):
    return int(hashlib.sha256(("E2-ext/part/v1/" + json.dumps(list(key))).encode()).hexdigest(), 16) % 2


def timeouts(sources):
    """{key: (label, original host label)} of the records with error == 'timeout'."""
    out = {}
    for label, path in sources:
        for line in open(path, encoding="utf-8"):
            r = json.loads(line)
            if r.get("error") != "timeout":
                continue
            k = tuple(r["key"])
            h = r.get("host") or {}
            out[k] = (label, h.get("account") or r.get("shard") or label)
    return out


def main(argv):
    sources = []
    while "--from" in argv:
        i = argv.index("--from")
        lab, path = argv[i + 1].split("=", 1)
        sources.append((lab, path))
        del argv[i:i + 2]
    i = argv.index("--part")
    part = int(argv[i + 1])
    del argv[i:i + 2]
    for flag, val in (("--mode", "least"), ("--domain", "trimmed"), ("--timeout", BUDGET),
                      ("--order", "record")):
        if flag in argv and argv[argv.index(flag) + 1] != val:
            sys.exit(f"E2-ext: {flag} must be {val} (R-C-1)")
    for bad in ("--limit", "--chars"):
        if bad in argv:
            sys.exit(f"E2-ext: {bad} is not allowed")
    argv = [a for a in argv if a != "--closure"]
    for flag in ("--mode", "--domain", "--timeout", "--order"):
        if flag in argv:
            j = argv.index(flag)
            del argv[j:j + 2]
    out = argv[argv.index("--out") + 1]
    if "--save-least" not in argv:
        argv += ["--save-least", os.path.join(out, "saved")]
    T = timeouts(sources)
    mine = {k: v for k, v in T.items() if part_of(k) == part}
    fp, host = code_fingerprint(), host_info()
    if fp["dirty"]:
        sys.exit("uncommitted changes in fingerprinted code: refusing to run E2-ext")
    plan0 = xc.plan

    def plan(path, mode):
        todo = [t for t in plan0(path, mode) if (t[0][0], t[0][1], t[1], t[2], t[3]) in mine]
        return sorted(todo, key=lambda t: rank((t[0][0], t[0][1], t[1], t[2], t[3])))

    run0 = xc.run_one

    def run_one(fn, args, timeout):
        key, tool, pidx, dom = args[0], args[1], args[2], args[3]
        k = (key[0], key[1], tool, pidx, dom)
        load0 = os.getloadavg()
        res = run0(fn, args, timeout)
        res.update(experiment="E2-ext", code_fingerprint=fp,
                   e2ext={"u": rank(k), "part": part, "budget_s": int(BUDGET),
                          "source": mine[k][0], "original_host": mine[k][1]},
                   host=dict(host, load_before=[round(x, 2) for x in load0],
                             load_after=[round(x, 2) for x in os.getloadavg()]))
        return res

    xc.plan = plan
    xc.run_one = run_one
    print(f"E2-ext part {part}: {len(mine)} of {len(T)} time-outs; host {host}", flush=True)
    xc.main(["--mode", "least", "--domain", "trimmed", "--timeout", BUDGET, "--order", "record",
             "--closure"] + argv)


if __name__ == "__main__":
    main(sys.argv[1:])
