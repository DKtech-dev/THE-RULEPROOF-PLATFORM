#!/usr/bin/env bash
# E0-R on GitHub Actions (R-C-5 amendment A1): E0's first stage, unchanged, on the rule files of
# one shard (sorted file list, index mod 20 = SHARD), then encrypt the output directory.
#   run_shard.sh SHARD RELEASE_RULES_DIR ARGFUSCATOR_MODELS_DIR OUT_DIR [JOBS]
# Pairs are chosen per rule file (exp_universal.tasks), so the 20 file subsets partition E0's
# pairs. Records are encrypted to ../e6_actions/results_pub.pem (R39: no public verdicts).
set -euo pipefail
K=$1; RULES=$2; MODELS=$3; OUT=$4; JOBS=${5:-3}
HERE=$(cd "$(dirname "$0")" && pwd); ROOT="$HERE/../../.."
W=$(mktemp -d); mkdir -p "$OUT" "$W/rules"
i=0; n=0
for f in $(ls "$RULES" | LC_ALL=C sort); do
  if [ $((i % 20)) -eq "$K" ]; then cp "$RULES/$f" "$W/rules/"; n=$((n+1)); fi; i=$((i+1))
done
{ echo "shard $K: $n of $i rule files"; echo "start $(date -u +%FT%TZ)"; echo "nproc $(nproc)"
  lscpu | grep 'Model name' || true; python3 --version; python3 -c 'import yaml;print("PyYAML",yaml.__version__)'
  echo "code $(git -C "$HERE" rev-parse HEAD)"
  echo "frozen src/robustness diff vs ca9d24a: $(git -C "$ROOT" diff --stat ca9d24a -- src experiments/robustness 2>/dev/null | tail -1)"; } > "$OUT/env.txt"
( cd "$ROOT" && python3 experiments/robustness/exp_universal.py --rules "$W/rules" --models "$MODELS" \
    --modifiers all --jobs "$JOBS" --timeout 240 --out "$W/res" ) > "$W/log.txt" 2>&1 || echo "exp_universal exit $?" >> "$OUT/env.txt"
echo "end $(date -u +%FT%TZ)" >> "$OUT/env.txt"
mkdir -p "$W/res"; tar -C "$W/res" -czf "$W/res.tgz" .
R="$W/res/universal_records.jsonl"; [ -f "$R" ] && echo "records $(wc -l < "$R") sha256 $(sha256sum "$R" | cut -d' ' -f1)" >> "$OUT/env.txt"
echo "tgz sha256 $(sha256sum "$W/res.tgz" | cut -d' ' -f1)" >> "$OUT/env.txt"
echo "traceback lines $(grep -c Traceback "$W/log.txt" || true)" >> "$OUT/env.txt"
openssl rand -hex 32 > "$W/k"
openssl enc -aes-256-cbc -pbkdf2 -salt -pass "file:$W/k" -in "$W/res.tgz" -out "$OUT/res.tgz.enc"
openssl pkeyutl -encrypt -pubin -inkey "$HERE/../e6_actions/results_pub.pem" -pkeyopt rsa_padding_mode:oaep -in "$W/k" -out "$OUT/key.enc"
rm -rf "$W"
