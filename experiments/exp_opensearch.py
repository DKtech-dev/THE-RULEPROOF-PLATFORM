"""E8: execute pySigma OpenSearch (Lucene) queries in a real local OpenSearch and compare every hit
with RuleProof's reference matcher.

For each rule the SQLite cross-check's solver-generated boundary events are indexed (witnesses,
non-matches, exclusion and identifier events, and their case mutations). Every event carries its
rule id and row number. Each rule's converted query runs as a query_string, filtered to that rule's
events. Two index mappings are compared: every string as a plain `keyword` (case-sensitive), and
as a `keyword` with a lowercase normalizer.
Usage: exp_opensearch.py <sigma_rules_dir> <out.json> [--url http://127.0.0.1:9200] [--limit N]
"""
import argparse
import glob
import json
import os
import sys
import time
from collections import Counter

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from ruleproof import clear_caches, matcher  # noqa: E402
from ruleproof.limits import WallTimeout, wall_limit  # noqa: E402
from ruleproof.logic import atoms  # noqa: E402
from ruleproof.sigma import dump_rule, load_rules  # noqa: E402
from ruleproof.xcheck import witnesses  # noqa: E402

MAPPINGS = {
    "keyword": {"date_detection": False, "numeric_detection": False, "dynamic_templates": [{"strings": {"match_mapping_type": "string", "mapping": {"type": "keyword"}}}]},
    "keyword_lowercase": {"date_detection": False, "numeric_detection": False, "dynamic_templates": [{"strings": {"match_mapping_type": "string",
                                                             "mapping": {"type": "keyword", "normalizer": "lc"}}}]},
}
SETTINGS = {"analysis": {"normalizer": {"lc": {"type": "custom", "filter": ["lowercase"]}}},
            "index.mapping.total_fields.limit": 20000, "index.max_result_window": 100000,
            "number_of_replicas": 0}


def collect(files, seconds=20):
    from sigma.backends.opensearch import OpensearchLuceneBackend
    from sigma.collection import SigmaCollection
    backend = OpensearchLuceneBackend()
    cases, skipped = [], Counter()
    for path in files:
        for rule in load_rules(path):
            clear_caches()
            if not rule.ok:
                skipped["ruleproof compile error"] += 1
                continue
            if any(a.kind in {"unsup", "keyword"} for a in atoms(rule.formula)):
                skipped["keyword or unsupported predicate"] += 1
                continue
            try:
                with wall_limit(seconds) as deadline:
                    rows, _ = witnesses(rule, deadline)
            except WallTimeout:
                skipped["witness timeout"] += 1
                continue
            events = [e for _, e in rows]
            truth = [matcher.evaluate(rule.doc, e) for e in events]
            if not any(t is not None for t in truth):
                skipped["no evaluable events"] += 1
                continue
            try:
                queries = backend.convert(SigmaCollection.from_yaml(dump_rule(rule.doc)))
            except Exception as exc:  # noqa: BLE001 - conversion failures are a result
                skipped[f"pySigma conversion: {type(exc).__name__}"] += 1
                continue
            if len(queries) != 1 or not isinstance(queries[0], str):
                skipped["not a single query"] += 1
                continue
            cases.append({"id": f"r{len(cases)}", "path": path, "title": rule.title, "query": queries[0],
                          "events": events, "truth": truth})
    return cases, skipped


def _index(url, name, mapping, cases):
    requests.delete(f"{url}/{name}", timeout=60)
    r = requests.put(f"{url}/{name}", json={"settings": SETTINGS, "mappings": MAPPINGS[mapping]}, timeout=60)
    r.raise_for_status()
    lines = []
    for case in cases:
        for row, event in enumerate(case["events"]):
            doc = {k: (v if isinstance(v, str) else json.dumps(v)) for k, v in event.items() if v is not None}
            doc.update(_rp_rule=case["id"], _rp_row=row)
            lines += [json.dumps({"index": {"_index": name}}), json.dumps(doc)]
    for start in range(0, len(lines), 4000):
        body = "\n".join(lines[start:start + 4000]) + "\n"
        resp = requests.post(f"{url}/_bulk", data=body.encode(), headers={"Content-Type": "application/x-ndjson"},
                             timeout=300).json()
        if resp.get("errors"):
            err = next(i for i in resp["items"] if "error" in i["index"])["index"]["error"]
            return f"{err.get('type')}: {err.get('reason', '')[:160]}"
    requests.post(f"{url}/{name}/_refresh", timeout=60)
    return None


MAX_QUERY = 200_000


def _query(url, name, case):
    if len(case["query"]) > MAX_QUERY:
        return {"id": case["id"], "title": case["title"], "error": "query too large for query_string"}
    query = {"bool": {"filter": [{"term": {"_rp_rule": case["id"]}}, {"query_string": {"query": case["query"]}}]}}
    try:
        resp = requests.post(f"{url}/{name}/_search", json={"query": query, "size": 1000, "_source": ["_rp_row"]},
                             timeout=120)
    except requests.RequestException as exc:
        return {"id": case["id"], "title": case["title"], "error": f"request failed: {type(exc).__name__}"}
    if resp.status_code != 200:
        return {"id": case["id"], "title": case["title"], "error": resp.json().get("error", {}).get("type", str(resp.status_code))}
    hits = {h["_source"]["_rp_row"] for h in resp.json()["hits"]["hits"]}
    diffs = [{"event": case["events"][i], "reference": t, "opensearch": i in hits}
             for i, t in enumerate(case["truth"]) if t is not None and t != (i in hits)]
    return {"id": case["id"], "title": case["title"], "path": case["path"], "query": case["query"],
            "compared": sum(t is not None for t in case["truth"]), "disagreements": len(diffs), "examples": diffs[:3]}


def run(url, cases, mapping):
    """Rules without dotted field names share one index; a dotted name can be an object path in one
    rule and a value in another, so each such rule gets its own index."""
    base = f"ruleproof-{mapping.replace('_', '-')}"
    dotted = [c for c in cases if any("." in k for e in c["events"] for k in e)]
    shared = [c for c in cases if c not in dotted]
    results = []
    error = _index(url, base, mapping, shared)
    if error:
        raise RuntimeError(error)
    results += [_query(url, base, c) for c in shared]
    for case in dotted:
        name = f"{base}-{case['id']}"
        error = _index(url, name, mapping, [case])
        results.append({"id": case["id"], "title": case["title"], "error": f"indexing: {error}"} if error
                       else _query(url, name, case))
        requests.delete(f"{url}/{name}", timeout=60)
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rules"); ap.add_argument("out")
    ap.add_argument("--url", default="http://127.0.0.1:9200"); ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    files = sorted(glob.glob(os.path.join(a.rules, "**", "*.yml"), recursive=True))
    if a.limit:
        files = files[:a.limit]
    started = time.perf_counter()
    cases, skipped = collect(files)
    collected = time.perf_counter() - started
    version = requests.get(a.url, timeout=30).json()["version"]["number"]
    out = {"opensearch": version, "rules_considered": len(files), "rules_compared": len(cases),
           "skipped": dict(skipped), "boundary_events": sum(len(c["events"]) for c in cases),
           "collect_seconds": collected, "modes": {}}
    details = {}
    for mapping in MAPPINGS:
        t = time.perf_counter()
        results = run(a.url, cases, mapping)
        ok = [r for r in results if "error" not in r]
        out["modes"][mapping] = {"rules_executed": len(ok), "query_errors": dict(Counter(r["error"] for r in results if "error" in r)),
                                 "rules_with_disagreement": sum(r["disagreements"] > 0 for r in ok),
                                 "events_compared": sum(r["compared"] for r in ok),
                                 "events_disagreeing": sum(r["disagreements"] for r in ok),
                                 "seconds": time.perf_counter() - t}
        details[mapping] = results
    json.dump({"summary": out, "details": details}, open(a.out, "w"), indent=1, default=str)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
