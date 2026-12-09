"""Export a seeded sample of SigmaHQ history edits for the browser/native equivalence test.

    python site/tests/export_pairs.py SIGMA_REPO E10_ROWS.jsonl OUT.json [--n 1000] [--seed browser-equivalence]

Each item carries both rule texts and the verdict recorded natively in the confirmatory run.
"""
import argparse
import json
import random
import subprocess


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("rows")
    ap.add_argument("out")
    ap.add_argument("--n", type=int, default=1000)
    ap.add_argument("--seed", default="browser-equivalence")
    a = ap.parse_args()
    rows = [r for r in map(json.loads, open(a.rows)) if r.get("kind") == "row"
            and r.get("outcome") == "detection-changed" and not r.get("multi_document")]
    sample = random.Random(a.seed).sample(rows, min(a.n, len(rows)))
    git = subprocess.Popen(["git", "-C", a.repo, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def blob(oid):
        git.stdin.write(oid.encode() + b"\n")
        git.stdin.flush()
        size = int(git.stdout.readline().split()[2])
        data = git.stdout.read(size)
        git.stdout.read(1)
        return data.decode("utf-8")
    items = [{"id": f"{r['commit'][:10]}:{r['path']}", "old": blob(r["old"]), "new": blob(r["new"]),
              "native": r["verdict"], "native_timeout": bool(r.get("timeout"))} for r in sample]
    json.dump({"seed": a.seed, "population": len(rows), "items": items}, open(a.out, "w"))
    print(f"{len(items)} of {len(rows)} pairs")


if __name__ == "__main__":
    main()
