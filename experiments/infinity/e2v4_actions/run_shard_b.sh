#!/usr/bin/env bash
# E2-v4-B (registry): one shard. As run_shard.sh, except: (1) E0's first stage runs on the shard's
# rule files only (selected by hash from e2v4b_units.json); (2) the census keeps only the shard's
# listed units, at --timeout 3600 and a 12 GiB cap, as one process (model_v4/e2v4b_budget.py);
# (3) the packed E0 records are cut to the listed units, so analyse.py's plan is exactly them.
#   run_shard_b.sh SHARD RULES_DIR MODELS_DIR OUT_DIR
set -euo pipefail
K=$1; RULES=$2; MODELS=$3; OUT=$4
HERE=$(cd "$(dirname "$0")" && pwd); INF="$HERE/.."; ROOT="$HERE/../../.."; U="$HERE/e2v4b_units.json"
T0=$(date +%s); W=$(mktemp -d); mkdir -p "$OUT" "$W/rules"
n=0
for f in $(python3 "$HERE/e2v4b_select.py" rules "$U" "$K" "$RULES"); do cp "$RULES/$f" "$W/rules/"; n=$((n+1)); done
{ echo "E2-v4-B shard $K: $n rule files"; echo "start $(date -u +%FT%TZ)"; echo "nproc $(nproc)"
  lscpu | grep 'Model name' || true; free -g | sed -n 2p; python3 --version
  python3 -c 'import yaml;print("PyYAML",yaml.__version__)'; echo "code $(git -C "$HERE" rev-parse HEAD)"
  echo "pcc-check $(sha256sum "$ROOT/pcc/pcc-check" | cut -d' ' -f1)"; } > "$OUT/env.txt"
( cd "$ROOT" && python3 experiments/robustness/exp_universal.py --rules "$W/rules" --models "$MODELS" \
    --modifiers all --jobs 3 --timeout 240 --out "$W/e0" ) > "$W/e0.log" 2>&1 || echo "e0 exit $?" >> "$OUT/env.txt"
touch "$W/e0/universal_records.jsonl"
echo "e0 end $(date -u +%FT%TZ) records $(wc -l < "$W/e0/universal_records.jsonl")" >> "$OUT/env.txt"
python3 "$HERE/e2v4b_select.py" filter "$U" "$K" "$W/e0/universal_records.jsonl" "$W/e0_cut.jsonl" >> "$OUT/env.txt"
LEFT=$(( T0 + 19800 - $(date +%s) )); [ "$LEFT" -lt 60 ] && LEFT=60   # stop the census 330 min after start
echo "least budget ${LEFT}s (units not reached are NOT_RUN)" >> "$OUT/env.txt"
( cd "$INF/model_v4" && timeout "$LEFT" python3 e2v4b_budget.py --units "$U" --shard "$K" --mode least \
    --records "$W/e0_cut.jsonl" --rules "$W/rules" --models "$MODELS" \
    --out "$W/least_0" --domain trimmed --closure --timeout 3600 ) > "$W/least_0.log" 2>&1 || true
echo "least end $(date -u +%FT%TZ)" >> "$OUT/env.txt"
f="$W/least_0/least_records.jsonl"; [ -f "$f" ] || { mkdir -p "$W/least_0"; : > "$f"; }
echo "least records $(wc -l < "$f") planned $(grep -c '^[0-9]*/[0-9]* ' "$W/least_0.log" || true) last: $(tail -1 "$W/least_0.log" | grep -o '^[0-9]*/[0-9]*' || true)" >> "$OUT/env.txt"
echo "traceback lines e0 $(grep -c Traceback "$W/e0.log" || true) least $(grep -c Traceback "$W/least_0.log" || true)" >> "$OUT/env.txt"
mkdir -p "$W/pack"; cp "$W/e0_cut.jsonl" "$W/pack/e0_universal_records.jsonl"
cp "$f" "$W/pack/least_records_part0.jsonl"
( cd "$W/pack" && sha256sum * ) >> "$OUT/env.txt"
tar -C "$W/pack" -czf "$W/res.tgz" .
openssl rand -hex 32 > "$W/k"
openssl enc -aes-256-cbc -pbkdf2 -salt -pass "file:$W/k" -in "$W/res.tgz" -out "$OUT/res.tgz.enc"
openssl pkeyutl -encrypt -pubin -inkey "$HERE/../e6_actions/results_pub.pem" -pkeyopt rsa_padding_mode:oaep -in "$W/k" -out "$OUT/key.enc"
rm -rf "$W"
