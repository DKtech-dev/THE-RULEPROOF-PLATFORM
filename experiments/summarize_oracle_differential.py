#!/usr/bin/env python3
"""Summarise an E18 history differential (diff_oracle.py history output).

    summarize_e18.py E18_HISTORY.jsonl OUT.json

Per direction (A_and_not_B, B_and_not_A): the RuleProof × oracle status matrix, clashes with
their witnesses, and cross-replay results (each side's witness in the other side's matcher).
"""
import collections
import json
import sys


def main():
    rows = [json.loads(line) for line in open(sys.argv[1])]
    matrix, replay, errors = collections.Counter(), collections.Counter(), collections.Counter()
    clashes, rejected = [], []
    for r in rows:
        if r.get("error"):
            errors[r["error"][:60]] += 1
        for key, d in (r.get("dirs") or {}).items():
            matrix[f"rp={d['rp']} oracle={d['oracle']}"] += 1
            for side in ("rp_witness_in_oracle", "oracle_witness_in_rp"):
                if side in d:
                    v = d[side]
                    replay[f"{side}: {'ok' if v == 'ok' else 'undecided' if v == 'undecided' else 'REJECTED'}"] += 1
                    if v not in ("ok", "undecided"):
                        rejected.append({"commit": r["commit"], "path": r["path"], "direction": key,
                                         "side": side, "result": v})
            if d.get("clash"):
                clashes.append({"commit": r["commit"], "path": r["path"], "direction": key, **d})
    out = {"pairs": len(rows), "errors": dict(errors), "directions": dict(matrix.most_common()),
           "replay": dict(sorted(replay.items())), "clashes": clashes, "replay_rejections": rejected}
    json.dump(out, open(sys.argv[2], "w"), indent=1, ensure_ascii=False)
    print(json.dumps({k: out[k] for k in ("pairs", "errors", "directions", "replay")}, indent=1))
    print(f"clashes: {len(clashes)}, witness rejections: {len(rejected)}")


if __name__ == "__main__":
    main()
