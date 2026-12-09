#!/usr/bin/env bash
# E2-v4 (registry): one shard. (1) E0's first stage at 9688134 on the shard's rule files
# (sorted index mod 20 = SHARD), giving hardened rules and v3 verdicts; (2) the census of least
# repairs under model v4, scope (ii), on every trimmed unit with a CommandLine atom, two
# processes split by key parity; (3) encrypt both record files (R39).
#   run_shard.sh SHARD RULES_DIR MODELS_DIR OUT_DIR
set -euo pipefail
K=$1; RULES=$2; MODELS=$3; OUT=$4
HERE=$(cd "$(dirname "$0")" && pwd); INF="$HERE/.."; ROOT="$HERE/../../.."
T0=$(date +%s); W=$(mktemp -d); mkdir -p "$OUT" "$W/rules"
i=0; n=0
for f in $(ls "$RULES" | LC_ALL=C sort); do
  if [ $((i % 20)) -eq "$K" ]; then cp "$RULES/$f" "$W/rules/"; n=$((n+1)); fi; i=$((i+1))
done
{ echo "shard $K: $n of $i rule files"; echo "start $(date -u +%FT%TZ)"; echo "nproc $(nproc)"
  lscpu | grep 'Model name' || true; free -g | sed -n 2p; python3 --version
  python3 -c 'import yaml;print("PyYAML",yaml.__version__)'; echo "code $(git -C "$HERE" rev-parse HEAD)"
  echo "pcc-check $(sha256sum "$ROOT/pcc/pcc-check" | cut -d' ' -f1)"; } > "$OUT/env.txt"
( cd "$ROOT" && python3 experiments/robustness/exp_universal.py --rules "$W/rules" --models "$MODELS" \
    --modifiers all --jobs 3 --timeout 240 --out "$W/e0" ) > "$W/e0.log" 2>&1 || echo "e0 exit $?" >> "$OUT/env.txt"
echo "e0 end $(date -u +%FT%TZ) records $(wc -l < "$W/e0/universal_records.jsonl" 2>/dev/null || echo 0)" >> "$OUT/env.txt"
touch "$W/e0/universal_records.jsonl"
LEFT=$(( T0 + 19200 - $(date +%s) )); [ "$LEFT" -lt 60 ] && LEFT=60   # stop the census 320 min after start
echo "least budget ${LEFT}s (units not reached are NOT_RUN)" >> "$OUT/env.txt"
for p in 0 1; do
  ( cd "$INF/model_v4" && E2V4_PART="$p/2" timeout "$LEFT" python3 exp_certify_v4_census.py --mode least \
      --records "$W/e0/universal_records.jsonl" --rules "$W/rules" --models "$MODELS" \
      --out "$W/least_$p" --domain trimmed --closure --timeout 900 ) > "$W/least_$p.log" 2>&1 &
done
wait || true
echo "least end $(date -u +%FT%TZ)" >> "$OUT/env.txt"
for p in 0 1; do
  f="$W/least_$p/least_records.jsonl"; [ -f "$f" ] || { mkdir -p "$W/least_$p"; : > "$f"; }
  echo "least part $p records $(wc -l < "$f") planned $(grep -c '^[0-9]*/[0-9]* ' "$W/least_$p.log" || true) last: $(tail -1 "$W/least_$p.log" | grep -o '^[0-9]*/[0-9]*' || true)" >> "$OUT/env.txt"
done
echo "traceback lines e0 $(grep -c Traceback "$W/e0.log" || true) least $(cat "$W"/least_*.log | grep -c Traceback || true)" >> "$OUT/env.txt"
mkdir -p "$W/pack"; cp "$W/e0/universal_records.jsonl" "$W/pack/e0_universal_records.jsonl"
cp "$W/least_0/least_records.jsonl" "$W/pack/least_records_part0.jsonl"; cp "$W/least_1/least_records.jsonl" "$W/pack/least_records_part1.jsonl"
( cd "$W/pack" && sha256sum * ) >> "$OUT/env.txt"
tar -C "$W/pack" -czf "$W/res.tgz" .
openssl rand -hex 32 > "$W/k"
openssl enc -aes-256-cbc -pbkdf2 -salt -pass "file:$W/k" -in "$W/res.tgz" -out "$OUT/res.tgz.enc"
openssl pkeyutl -encrypt -pubin -inkey "$HERE/../e6_actions/results_pub.pem" -pkeyopt rsa_padding_mode:oaep -in "$W/k" -out "$OUT/key.enc"
rm -rf "$W"
