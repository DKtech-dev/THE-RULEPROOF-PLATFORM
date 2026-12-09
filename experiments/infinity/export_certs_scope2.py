"""Export E1-ii certificates (attacker scope (ii), arbitrary first token) for the binder.

Runs export_certs.py unchanged on E1-ii records, after importing exp_certify_scope2, which builds
the τ⁺ chain with `GlobalModel.of(profile, None)`. Certificate ids hash the same fields as
scope (i), so the output must go to its own directory. Afterwards every row (`<id>.json` and
`index.jsonl`) gets `"scope": "ii"`.

  python exp_certify... ; python export_certs_scope2.py --records <out/e1ii/robust_records.jsonl> \
      --rules DIR --models DIR --out DIR [--chars] [--only-certified]
"""
from __future__ import annotations

import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import exp_certify_scope2  # noqa: E402,F401  (patches certify.stage_sfts before use)
import export_certs  # noqa: E402

SCOPE = "ii (first token unrestricted)"


def tag(outdir):
    for p in glob.glob(os.path.join(outdir, "*.json")):
        row = json.load(open(p))
        row["scope"] = SCOPE
        json.dump(row, open(p, "w"), indent=1)
    idx = os.path.join(outdir, "index.jsonl")
    if os.path.exists(idx):
        rows = [json.loads(line) for line in open(idx)]
        with open(idx, "w") as fh:
            for r in rows:
                r["scope"] = SCOPE
                fh.write(json.dumps(r) + "\n")


if __name__ == "__main__":
    argv = sys.argv[1:]
    export_certs.main(argv)
    tag(argv[argv.index("--out") + 1])
