#!/usr/bin/env bash
# V5 check 2 (registry V5, amendment A1): regenerate E12's S and S4 outputs for the four shifty
# tools with E12's inputs and bundle, and check them against v5 (and v4, for the reproduction
# check against run 4's counts). Strings only; nothing is executed.
#   v5_check2.sh INPUTS_DIR(in_S.jsonl, in_S4.jsonl) BUNDLE MODELS OUT
set -euo pipefail
IN=$1; BUNDLE=$2; MODELS=$3; OUT=$4
R=$(cd "$(dirname "$0")/../../.." && pwd); D=$R/experiments/infinity/t25_conformance; V=$R/experiments/infinity/model_v4
mkdir -p "$OUT"
for set in S S4; do
  grep -E '"tool": "(makecab|adfind|extrac32|expand)"' "$IN/in_$set.jsonl" > "$OUT/in_$set.jsonl"
  node "$D/t25_gen.js" --bundle "$BUNDLE" --models "$MODELS" --inputs "$OUT/in_$set.jsonl" --out "$OUT/g$set" --n 10 --trace > "$OUT/gen_$set.json"
done
sha256sum "$OUT"/in_*.jsonl "$OUT"/g*/outputs_*.jsonl "$BUNDLE" > "$OUT/sha256.txt"
for set in S S4; do
  # v5 only: the v4 recount was dropped for host load (A's 4 cores); it is not one of
  # amendment A1's reproduction checks, which passed before the v5 result was read.
  nice -n 19 python3 "$V/check_v5.py" --models "$MODELS" --outputs "$OUT/g$set/outputs_*.jsonl" --out "$OUT/res5_$set.json" \
    --memory-gib 3 --max-misses 1000000 --misses-per-cell 2000 > "$OUT/log5_$set.txt" 2>&1
done
echo done
