#!/usr/bin/env python3
"""E10 decision coverage under four partition definitions (answers review 1, M3).

    coverage_definitions.py SIGMA_REPO E10_ROWS.jsonl OUT.json
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from ruleproof.sigma import load_yaml_docs  # noqa: E402


def main():
    repo, rows_path, out = sys.argv[1:4]
    rows = [r for r in map(json.loads, open(rows_path)) if r.get("kind") == "row"]
    git = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def blob(oid):
        git.stdin.write(oid.encode() + b"\n")
        git.stdin.flush()
        h = git.stdout.readline().split()
        d = git.stdout.read(int(h[2]))
        git.stdout.read(1)
        return d.decode("utf-8")

    definition_only = 0
    for r in rows:
        if r["outcome"] != "metadata-only" or r.get("multi_document"):
            continue
        try:
            a = [d for d in load_yaml_docs(blob(r["old"])) if d is not None]
            b = [d for d in load_yaml_docs(blob(r["new"])) if d is not None]
        except Exception:  # noqa: BLE001 - unparsable here means not counted
            continue
        if (len(a) == 1 and len(b) == 1 and isinstance(a[0], dict) and isinstance(b[0], dict)
                and a[0].get("logsource") != b[0].get("logsource")):
            definition_only += 1
    det = [r for r in rows if r["outcome"] == "detection-changed"]
    single = [r for r in det if not r.get("multi_document")]
    dec = lambda xs: sum(r["verdict"] != "UNDETERMINED" for r in xs)  # noqa: E731
    res = {
        "A. 1.0.0rc3 partition (protocol primary metric)": {"decided": dec(det), "total": len(det)},
        "B. rc2 partition: single-document edits only (multi-document files excluded)": {"decided": dec(single), "total": len(single)},
        "C. rc2 partition, definition-only logsource edits counted UNDETERMINED as rc2 did (multi-document files excluded; definition-only edits scored as in rc2)":
            {"decided": dec(single), "total": len(single) + definition_only},
        "D. rc2 partition, definition-only edits with the current verdict (EQUIVALENT)":
            {"decided": dec(single) + definition_only, "total": len(single) + definition_only},
    }
    json.dump(res, open(out, "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
