"""E7: deployability of B0, H (and rho) in a real Sigma back-end engine (EXPERIMENT_REGISTRY E7).

Each detector is converted with pySigma's SQLite back-end and executed in SQLite (Python
sqlite3), with REGEXP bound to Python `re` (the execution model of the Zircolite Sigma tool).
The engine's matches are compared with RuleProof's matcher (`exp_baselines._safe_eval`) on the
same events:
- AMIDES attack events (amides_matches.json): recall side;
- distinct OpTC benign events of the given days (E6-A1 extraction): false-positive side.

Detectors:
- B0: the original SigmaHQ rule;
- H: OMEGA's hardened rule, after the portable regex translation (E4); only when P1 and P3 hold;
- R (optional, --least DIR): the least repair rho as a Sigma rule. Original OR, per group,
  (cubes AND CommandLine|re: regex of L(H_v)), the regex by state elimination over the
  certificate's class NFA (lstar_regex.py).

Disagreements are classified:
- 'non-ascii-case': the event's text contains a non-ASCII character whose case folding differs
  (SQLite LIKE folds ASCII only);
- 'regex': the detector uses REGEXP and the disagreement is not explained otherwise;
- 'other'.

Output:
- deploy.json: aggregate counts, publishable;
- deploy_private.jsonl: per-rule detail naming rules and event indices, private.

  <venv with pySigma>/bin/python exp_deploy.py --records <v3 universal_records.jsonl> \
      --rules <sigma process_creation> --attacks experiments/robustness/data/amides_matches.json \
      --days <optc day dir> ... --out DIR [--limit N]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import time
from collections import Counter

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))

from exp_baselines import _safe_eval, code_version, original_doc, rule_paths  # noqa: E402
from exp_optc_fp import detection_fields, load_days  # noqa: E402


def _regexp(pattern, value):
    if value is None:
        return 0
    try:
        return 1 if re.search(pattern, value) else 0
    except re.error:
        return 0


def make_db(events, fields):
    con = sqlite3.connect(":memory:")
    con.create_function("REGEXP", 2, _regexp, deterministic=True)
    cols = sorted(fields)
    con.execute("CREATE TABLE logs (rowid_ INTEGER PRIMARY KEY, " +
                ", ".join(f'"{c}" TEXT' for c in cols) + ")")
    for i, e in enumerate(events):
        con.execute("INSERT INTO logs VALUES (?" + ", ?" * len(cols) + ")",
                    [i] + [None if e.get(c) is None else str(e.get(c)) for c in cols])
    con.commit()
    return con


def convert(doc):
    """SQL WHERE clauses for one Sigma document, or raise."""
    from sigma.backends.sqlite import sqliteBackend
    from sigma.collection import SigmaCollection
    qs = sqliteBackend().convert(SigmaCollection.from_yaml(yaml.safe_dump(doc, allow_unicode=True,
                                                                          sort_keys=False)))
    return qs


def engine_matches(con, queries):
    out = set()
    for q in queries:
        q2 = q.replace("SELECT * FROM logs", "SELECT rowid_ FROM logs", 1)
        for (i,) in con.execute(q2):
            out.add(i)
    return out


_NONASCII_CASE = re.compile(r"[^\x00-\x7f]")


def classify(ev, doc_text):
    s = " ".join(str(v) for v in ev.values())
    if any(ch.lower() != ch.upper() for ch in _NONASCII_CASE.findall(s)):
        return "non-ascii-case"
    if "|re" in doc_text:
        return "regex"
    return "other"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--attacks", required=True)
    ap.add_argument("--evasions", help="amides_evasions.json: the public AMIDES evasion events")
    ap.add_argument("--days", nargs="*", default=[])
    ap.add_argument("--least", help="dir of saved least repairs: detector R")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    t0 = time.time()
    import backend_check as bc

    attacks = [r["event"] for r in json.load(open(a.attacks, encoding="utf-8"))]
    benign, days = load_days(a.days) if a.days else ([], [])
    benign = [{k: e[k] for k in ("Image", "ParentImage", "CommandLine", "User") if e.get(k)}
              for e in benign]
    sets = {"attack": attacks, "benign": benign}
    if a.evasions:
        sets["evasion"] = [r["event"] for r in json.load(open(a.evasions, encoding="utf-8"))]

    paths = rule_paths(a.rules)
    recs = [json.loads(l) for l in open(a.records, encoding="utf-8")]
    if a.limit:
        recs = recs[:a.limit]
    dets = {}                      # (kind, rule|title[, tool]) -> doc
    skipped = Counter()
    for r in recs:
        if r["rule"] not in paths:
            skipped["rule file not found"] += 1
            continue
        doc = original_doc(paths[r["rule"]], r["title"])
        if doc is None:
            skipped["rule does not compile"] += 1
            continue
        rk = r["rule"] + "|" + r["title"]
        dets.setdefault(("B0", rk), doc)
        h = r.get("hardening") or {}
        if h.get("p1") is True and h.get("p3") is True and h.get("yaml"):
            hd = yaml.safe_load(h["yaml"])
            nd, outcomes, _ = bc.translate_doc(hd)
            if nd is None:
                skipped["H: portable translation not validated"] += 1
            else:
                dets[("H", rk, r["tool"])] = nd

    fields = set()
    for d in dets.values():
        fields |= detection_fields(d)
    for evs in sets.values():
        for e in evs:
            fields |= set(e)
    dbs = {k: make_db(v, fields) for k, v in sets.items()}

    C = Counter()
    priv = open(os.path.join(a.out, "deploy_private.jsonl"), "w", encoding="utf-8") \
        if os.path.isdir(a.out) or not os.makedirs(a.out, exist_ok=True) else None
    for n, (dk, doc) in enumerate(dets.items()):
        kind = dk[0]
        try:
            qs = convert(doc)
            C[(kind, "converted")] += 1
        except Exception as e:
            C[(kind, "conversion_error", type(e).__name__)] += 1
            priv.write(json.dumps({"det": list(dk), "conversion_error": bc._msg(e)}) + "\n")
            continue
        text = yaml.safe_dump(doc, allow_unicode=True)
        row = {"det": list(dk)}
        for sname, evs in sets.items():
            try:
                eng = engine_matches(dbs[sname], qs)
            except Exception as e:
                C[(kind, sname, "query_error", type(e).__name__)] += 1
                row[sname] = {"query_error": bc._msg(e)}
                continue
            ref, und = set(), 0
            for j, ev in enumerate(evs):
                v = _safe_eval(doc, ev)
                if v is None:
                    und += 1
                elif v:
                    ref.add(j)
            only_eng, only_ref = sorted(eng - ref), sorted(ref - eng)
            C[(kind, sname, "events_compared")] += len(evs)
            C[(kind, sname, "matcher_matches")] += len(ref)
            C[(kind, sname, "engine_matches")] += len(eng)
            C[(kind, sname, "undecided_by_matcher")] += und
            C[(kind, sname, "detectors_agreeing_on_all_events")] += int(not only_eng and not only_ref)
            for j in only_eng:
                C[(kind, sname, "engine_only", classify(evs[j], text))] += 1
            for j in only_ref:
                C[(kind, sname, "matcher_only", classify(evs[j], text))] += 1
            row[sname] = {"engine_only": only_eng[:50], "matcher_only": only_ref[:50],
                          "n_engine_only": len(only_eng), "n_matcher_only": len(only_ref)}
        priv.write(json.dumps(row) + "\n")
        priv.flush()
        if (n + 1) % 25 == 0:
            print(f"{n + 1}/{len(dets)} detectors, {time.time() - t0:.0f}s", flush=True)
    priv.close()
    J = {" | ".join(map(str, k)): v for k, v in sorted(C.items(), key=lambda kv: str(kv[0]))}
    summary = {"code_version": code_version(), "experiment": "E7",
               "engine": "pySigma sqlite backend, SQLite with REGEXP = Python re",
               "detectors": Counter(k[0] for k in dets), "skipped": dict(skipped),
               "events": {k: len(v) for k, v in sets.items()},
               "days": days, "counts": J, "elapsed_s": round(time.time() - t0, 1)}
    json.dump(summary, open(os.path.join(a.out, "deploy.json"), "w"), indent=1, default=str)
    print(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    main()
