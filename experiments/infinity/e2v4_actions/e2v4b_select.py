#!/usr/bin/env python3
"""E2-v4-B (registry): runner-side selection by hashed identifiers (R39: no names in plain text).

  e2v4b_select.py rules  UNITS SHARD RULES_DIR         -> prints the shard's rule file names
  e2v4b_select.py filter UNITS SHARD E0_IN E0_OUT      -> E0 records cut to the shard's units;
                                                          prints "found F of N listed units"
"""
import hashlib, json, os, sys


def h(label, s):
    return hashlib.sha256((label + s).encode()).hexdigest()


def main():
    cmd, units, shard = sys.argv[1], sys.argv[2], int(sys.argv[3])
    sh = json.load(open(units, encoding="utf-8"))["shards"][shard]
    if cmd == "rules":
        want = set(sh["rules"])
        for f in sorted(os.listdir(sys.argv[4])):
            if h("E2-v4-B/rule/v1/", f) in want:
                print(f)
        return
    want, found = set(sh["units"]), set()
    with open(sys.argv[4], encoding="utf-8") as fi, open(sys.argv[5], "w", encoding="utf-8") as fo:
        for line in fi:
            r = json.loads(line)
            keep = []
            for pr in r.get("profiles", []):
                u = h("E2-v4-B/unit/v1/", json.dumps([r["rule"], r["title"], r["tool"], pr["profile"], "trimmed"]))
                if u in want:
                    keep.append(pr); found.add(u)
            if keep:
                r["profiles"] = keep
                fo.write(json.dumps(r) + "\n")
    print(f"found {len(found)} of {len(want)} listed units")


if __name__ == "__main__":
    main()
