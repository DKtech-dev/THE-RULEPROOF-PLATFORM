"""E11: hardening P1/P3 under attacker scope (ii), arbitrary first token (finding R6-1).

OMEGA's hardening (`obf_repair.harden`) synthesises the hardened rule from a character summary of
the tool's profiles (no global model). It then proves P3, "τ⁺(L(original)) ⊆ L(hardened)", with
`GlobalModel.of(profile, tool)`, that is, under scope (i). This experiment re-runs `harden`
unchanged, except that `GlobalModel.of` is called with tool = None (scope (ii)). Checks and
outcomes:
- the emitted YAML must equal the v3 record's YAML (`yaml_same`), which sanity-checks that
  synthesis does not depend on the scope;
- P1 does not depend on the scope;
- P3 under scope (ii): True / False (with counterexample kind) / None (inconclusive), set
  against the v3 (scope (i)) P3.

Units: every v3 record whose hardening was attempted without a time-out or error. Time limit:
the pipeline's own, HARDEN_FACTOR × 240 s × number of profiles. The patch is applied before
any worker forks, so frozen code is called, not edited.

  python exp_harden_scope2.py --records <v3 universal_records.jsonl> --rules DIR --models DIR \
      --out DIR [--limit N]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "robustness"))

import exp_certify as xc  # noqa: E402
from ruleproof import argfuscator_global as ag, obf_repair as orp  # noqa: E402

HARDEN_FACTOR, TIMEOUT = 2, 240
_of = ag.GlobalModel.of.__func__


@classmethod
def _of_scope2(cls, profile, tool=None):
    return _of(cls, profile, None)


ag.GlobalModel.of = _of_scope2


def task(key, tool, v3yaml):
    rule = xc.G["rules"][key]
    profiles = xc.G["models"][tool]
    t0 = time.time()
    h = orp.harden(rule, profiles, tool)
    return {"p1": h.p1, "p1_solver": h.p1_solver, "p3": h.p3, "cex_kind": h.cex_kind,
            "reason": h.reason, "yaml_same": (h.yaml_text == v3yaml) if v3yaml else None,
            "emitted": h.doc is not None, "seconds": round(time.time() - t0, 2)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args(argv)
    xc.load(a.rules, a.models)
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, "harden_scope2_records.jsonl")
    done = {tuple(json.loads(l)["key"]) for l in open(path)} if os.path.exists(path) else set()
    todo = []
    for line in open(a.records, encoding="utf-8"):
        r = json.loads(line)
        h = r.get("hardening")
        if h and "error" not in h:
            todo.append(((r["rule"], r["title"]), r["tool"], h.get("yaml"), h.get("p1"), h.get("p3"),
                         len(r["profiles"])))
    if a.limit:
        todo = todo[:a.limit]
    version = xc.code_version()
    with open(path, "a", encoding="utf-8") as fh:
        for i, (key, tool, y, p1, p3, npro) in enumerate(todo):
            k = [key[0], key[1], tool]
            if tuple(k) in done:
                continue
            limit = HARDEN_FACTOR * TIMEOUT * npro
            res = (xc.run_one(task, (key, tool, y), limit) if key in xc.G["rules"]
                   else {"error": "rule not compiled"})
            res.update(key=k, v3_p1=p1, v3_p3=p3, code_version=version, scope="ii")
            fh.write(json.dumps(res) + "\n")
            fh.flush()
            print(f"{i + 1}/{len(todo)} {tool} v3 p3={p3} -> scope(ii) p3={res.get('p3')} "
                  f"{res.get('error') or ''}", flush=True)


if __name__ == "__main__":
    main()
