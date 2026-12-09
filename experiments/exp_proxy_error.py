"""E15: how often do structural and count-based proxies misjudge the semantic effect of an edit?

Ground truth: RuleProof verdicts from an E10 (1.0.0rc3) run, restricted to edits decided with both
directions replayed or refuted (EQUIVALENT, BROADENED, NARROWED, CHANGED) within one scope.

Proxies, each applied to the two versions of every decided edit:
  P1 ratchet   The Exclusion Ratchet's decision rule (Dhananjeyan & U, arXiv:2608.31062,
               artifact doi:10.5281/zenodo.22107282, src/detector.py): suppression iff the
               distinct negated predicates grew (or kept their number and gained literal
               values) and no new non-trivial selection predicate appeared; relaxation is
               the mirror. Their predicates come from Long & Evans's PGIR, which is not
               redistributed; here predicates are extracted from RuleProof's parse of the
               same YAML (field|modifiers with its literal values, polarity from the
               condition). This is their criterion on a different extraction, not their
               pipeline.
  P2 structural  value-set comparison per (identifier polarity, field|modifiers): only additions
               in positive and removals in negative context -> "broadened"; the mirror ->
               "narrowed"; none -> "unchanged"; both -> "mixed".
  P3 pysigma   identical pySigma SQLite queries -> "no change" (rc2 baseline B3).
Usage: exp_proxy_error.py <sigma_repo> <e10o.jsonl> <out.json>
"""
from __future__ import annotations

import collections
import json
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))

from ruleproof.sigma import load_yaml_docs, parse_condition, expand_condition  # noqa: E402

DECIDED = ("EQUIVALENT", "BROADENED", "NARROWED", "CHANGED")


def _polarities(ast, sign, out):
    kind = ast[0]
    if kind == "id":
        out[ast[1]].add(sign)
    elif kind == "not":
        _polarities(ast[1], not sign, out)
    elif kind in ("and", "or"):
        for child in ast[1]:
            _polarities(child, sign, out)


def predicates(doc):
    """{(context, field|mods, values)} with context POS/NEG/MIX, as distinct predicates."""
    det = doc["detection"]
    conds = det["condition"] if isinstance(det["condition"], list) else [det["condition"]]
    ids = {k: v for k, v in det.items() if k != "condition"}
    pol = collections.defaultdict(set)
    for c in conds:
        _polarities(expand_condition(parse_condition(c), ids), True, pol)
    out = set()
    for name, value in ids.items():
        ctx = {frozenset({True}): "POS", frozenset({False}): "NEG"}.get(frozenset(pol.get(name, ())), "MIX")
        if not pol.get(name):
            continue
        maps = value if isinstance(value, list) else [value]
        for m in maps:
            if isinstance(m, dict):
                for key, vals in m.items():
                    vals = vals if isinstance(vals, list) else [vals]
                    out.add((ctx, str(key), tuple(str(v) for v in vals)))
            else:
                out.add((ctx, "<keyword>", (str(m),)))
    return out


def _trivial(p):
    return p[0] == "POS" and p[2] in (("*",), ("",))


def ratchet(a, b):
    pa, pb = predicates(a), predicates(b)
    neg = lambda s: {p for p in s if p[0] == "NEG"}
    pos = lambda s: {p for p in s if p[0] == "POS" and not _trivial(p)}
    vals = lambda s: sum(len(p[2]) for p in s)
    dp, dn = len(pos(pb)) - len(pos(pa)), len(neg(pb)) - len(neg(pa))
    vn = vals(neg(pb)) - vals(neg(pa))
    if (dn > 0 or (dn == 0 and vn > 0)) and dp <= 0:
        return "suppression"
    if (dn < 0 or (dn == 0 and vn < 0)) and dp >= 0:
        return "relaxation"
    return "other"


def structural(a, b):
    """Best-effort structural proxy: a new or removed conjunct (field item) narrows or broadens;
    values added to or removed from an existing OR list broaden or narrow (inverted for |all);
    negated context inverts both. Condition text changes are invisible to it, as to any
    predicate-level comparison."""
    def table(doc):
        t = collections.defaultdict(set)
        for ctx, key, values in predicates(doc):
            t[(ctx, key)].update(values)
        return t
    ta, tb = table(a), table(b)
    widen = narrow = False
    for k in set(ta) | set(tb):
        ctx, key = k
        conj = "|all" in key or key.endswith("all")
        if k not in ta or k not in tb:
            # Conventional reading, as in the Ratchet: a new selection constraint or a new
            # exclusion restricts the rule; removing either relaxes it.
            if ctx == "MIX":
                widen = narrow = True
            elif k not in ta:
                narrow = True
            else:
                widen = True
            continue
        else:
            added, removed = tb[k] - ta[k], ta[k] - tb[k]
            if not added and not removed:
                continue
            if added and removed:
                widen = narrow = True
                continue
            effect = "widen" if bool(added) != conj else "narrow"
        if ctx == "NEG":
            effect = {"widen": "narrow", "narrow": "widen"}[effect]
        if ctx == "MIX":
            widen = narrow = True
        elif effect == "widen":
            widen = True
        else:
            narrow = True
    return {(False, False): "unchanged", (True, False): "broadened", (False, True): "narrowed"}.get(
        (widen, narrow), "mixed")


def main(repo, rows_path, out):
    git = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def blob(oid):
        git.stdin.write(oid.encode() + b"\n")
        git.stdin.flush()
        size = int(git.stdout.readline().split()[2])
        data = git.stdout.read(size)
        git.stdout.read(1)
        return data

    rows = [json.loads(line) for line in open(rows_path)]
    rows = [r for r in rows if r.get("kind") == "row" and r.get("outcome") == "detection-changed"
            and not r.get("multi_document") and not r.get("logsource_changed") and r.get("verdict") in DECIDED]
    table = {"ratchet": collections.Counter(), "structural": collections.Counter(), "pysigma": collections.Counter()}
    examples = collections.defaultdict(list)
    skipped = 0
    for r in rows:
        try:
            a = load_yaml_docs(blob(r["old"]).decode("utf-8"))[0]
            b = load_yaml_docs(blob(r["new"]).decode("utf-8"))[0]
            labels = {"ratchet": ratchet(a, b), "structural": structural(a, b),
                      "pysigma": {"same-query": "no change", "different-query": "changed"}.get(r.get("pysigma"), "error")}
        except Exception:  # noqa: BLE001 - counted
            skipped += 1
            continue
        for proxy, label in labels.items():
            table[proxy][(label, r["verdict"])] += 1
            if len(examples[(proxy, label, r["verdict"])]) < 5:
                examples[(proxy, label, r["verdict"])].append({k: r[k] for k in ("commit", "path", "old", "new")})
    result = {"decided_edits": len(rows), "skipped": skipped,
              "tables": {p: {f"{lab} | {ver}": n for (lab, ver), n in sorted(t.items())} for p, t in table.items()},
              "examples": {" | ".join(k): v for k, v in examples.items()}}
    with open(out, "w") as stream:
        json.dump(result, stream, indent=1)
    for p, t in result["tables"].items():
        print(p)
        for k, n in t.items():
            print(f"  {n:6d}  {k}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
