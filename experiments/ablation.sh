#!/usr/bin/env bash
# Ablation runs of E1 (whole corpus): each optimisation disabled alone, then all together.
# Run on an otherwise idle machine at the frozen commit; timings are the measurement, and
# verdicts must be identical across settings (each switch is an exact rewrite).
# Usage: experiments/ablation.sh SIGMA_RULES_DIR OUT_DIR [WORKERS]
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
RULES=$1; OUT=$2; WORKERS=${3:-4}
mkdir -p "$OUT"
git rev-parse HEAD > "$OUT/commit.txt"
for setting in none union trie universal probe union,trie,universal,probe; do
  ablate=$([ "$setting" = none ] && echo "" || echo "$setting")
  start=$(date +%s.%N)
  RULEPROOF_ABLATE="$ablate" .venv/bin/python experiments/exp_corpus.py "$RULES" "$OUT/e1-${setting//,/+}.json" \
      --workers "$WORKERS" > "$OUT/e1-${setting//,/+}.log" 2>&1
  end=$(date +%s.%N)
  echo "$setting $(echo "$end - $start" | bc)" | tee -a "$OUT/wall.txt"
done
