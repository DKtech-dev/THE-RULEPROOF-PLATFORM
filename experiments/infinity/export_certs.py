"""Regenerate and keep the certificates of E1 records, for the binding check (L21).

E1 (exp_certify.py --mode robust) checks each certificate with pcc-check and records only its
SHA-256. The binding check needs the certificate files. This script rebuilds the certificate
of every group of the selected records, with the same code path (certify.certify_group), and
writes:

- DIR/<id>_<g>.pcc.gz: the certificate text;
- DIR/<id>_<g>.json: its binding inputs: rule file, title, tool, profile index, domain, group
  index, recorded and regenerated SHA-256, and pcc-check's verdict.

A regenerated SHA-256 equal to the recorded one also shows that certificate production is
deterministic. A mismatch is reported, never hidden.

Private output: it names rules and tools.

  python export_certs.py --records robust_records.jsonl --rules DIR --models DIR --out DIR
         [--chars] [--limit N] [--only-certified]
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
sys.path.insert(0, HERE)

import certify  # noqa: E402
import exp_certify as xc  # noqa: E402
from ruleproof import universal as uv  # noqa: E402


def export_one(rec, outdir, chars):
    key = (rec["rule"], rec["title"])
    rule = xc.G["rules"][key]
    profile = xc._profile(rec["tool"], rec["profile"])
    ident = hashlib.sha1(json.dumps([rec["rule"], rec["title"], rec["tool"], rec["profile"],
                                     rec["domain"], chars]).encode()).hexdigest()[:16]
    rows = []
    for gi, (g, grec) in enumerate(zip(uv.phi_groups(rule), rec["groups"])):
        if not grec.get("outcome", "").startswith("VERIFIED"):
            continue
        tmp = os.path.join(outdir, f"{ident}_{gi}.pcc")
        meta = {"rule": rec["rule"], "tool": rec["tool"], "profile": rec["profile"],
                "domain": rec["domain"]}
        r2, _ = certify.certify_group(rule, profile, rec["tool"], rec["domain"], g.phi,
                                      meta=meta, keep=tmp, chars=chars)
        with open(tmp, "rb") as fh, gzip.open(tmp + ".gz", "wb") as gz:
            gz.write(fh.read())
        os.remove(tmp)
        row = {"id": f"{ident}_{gi}", "rule": rec["rule"], "title": rec["title"],
               "tool": rec["tool"], "profile": rec["profile"], "domain": rec["domain"],
               "group": gi, "format": "PCC 2" if chars else "PCC 1",
               "phi": repr(g.phi), "cubes": [{str(k): v for k, v in c.items()} for c in g.vals],
               # source text of each non-command-line atom a cube mentions, so that a binder can
               # read the cubes without RuleProof's internal atom identifiers
               "atoms": {str(k): getattr(a, "text", repr(a)) for k, a in g.free.items()},
               "recorded_sha256": grec.get("sha256"), "sha256": r2.get("sha256"),
               "deterministic": (grec.get("sha256") == r2.get("sha256")
                                 if grec.get("format", "PCC 1") == r2.get("format") else None),
               "outcome": r2.get("outcome")}
        with open(os.path.join(outdir, f"{ident}_{gi}.json"), "w") as fh:
            json.dump(row, fh, indent=1)
        rows.append(row)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--chars", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only-certified", action="store_true")
    a = ap.parse_args(argv)
    xc.load(a.rules, a.models)
    os.makedirs(a.out, exist_ok=True)
    recs = [json.loads(line) for line in open(a.records, encoding="utf-8")]
    if a.only_certified:
        recs = [r for r in recs if r.get("verdict") == "CERTIFIED"]
    if a.limit:
        recs = recs[:a.limit]
    index = os.path.join(a.out, "index.jsonl")
    with open(index, "a", encoding="utf-8") as fh:
        for i, r in enumerate(recs):
            try:
                rows = export_one(r, a.out, a.chars)
            except Exception as e:      # reported, not hidden
                rows = [{"rule": r.get("rule"), "tool": r.get("tool"), "profile": r.get("profile"),
                         "error": f"{type(e).__name__}: {e}"}]
            for row in rows:
                fh.write(json.dumps(row) + "\n")
            fh.flush()
            print(f"{i + 1}/{len(recs)} {r['rule']} {r['tool']} p{r['profile']} "
                  f"{[x.get('deterministic', x.get('error')) for x in rows]}", flush=True)


if __name__ == "__main__":
    main()
