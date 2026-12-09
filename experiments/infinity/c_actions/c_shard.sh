#!/usr/bin/env bash
# Amendment A-H (registry) to R-C-1 (E2-ext) and R-C-2 (E2-ii part (b)): one GitHub-hosted shard.
# Inputs come from inputs.tgz.enc (AES-256, key in the repository secret E2C_INPUT_KEY; the unit
# lists are subsets of the EVADABLE units and stay private, R39). Code and settings as registered:
#   ext: exp_certify_ext.py, parts 0 and 1 as two processes, on the shard's time-outs only;
#   ii:  exp_certify_least_scope2.py, two processes on alternate positions of the shard's units.
# Records and logs are encrypted with the RSA public key, as in E2-v4-B.
#   c_shard.sh SHARD_ID RULES_DIR MODELS_DIR OUT_DIR       (SHARD_ID like ext-3 or ii-12)
set -euo pipefail
ID=$1; RULES=$2; MODELS=$3; OUT=$4
HERE=$(cd "$(dirname "$0")" && pwd); INF="$HERE/.."; ROOT="$HERE/../../.."
T0=$(date +%s); W=$(mktemp -d); mkdir -p "$OUT" "$W/in" "$W/pack"
[ -n "${E2C_INPUT_KEY:-}" ] || { echo "E2C_INPUT_KEY secret not set" | tee "$OUT/env.txt"; exit 1; }
printf '%s' "$E2C_INPUT_KEY" > "$W/k"
openssl enc -d -aes-256-cbc -pbkdf2 -pass "file:$W/k" -in "${C_INPUTS:-$HERE/inputs.tgz.enc}" | tar -xz -C "$W/in"; rm -f "$W/k"
python3 "$HERE/c_select.py" "$W/in" "$ID" "$W"     # writes $W/from.jsonl or $W/units_{0,1}.jsonl, prints counts
{ echo "A-H shard $ID"; echo "start $(date -u +%FT%TZ)"; echo "nproc $(nproc)"
  lscpu | grep 'Model name' || true; free -g | sed -n 2p; python3 --version
  echo "code $(git -C "$HERE" rev-parse HEAD)"; echo "pcc-check $(sha256sum "$ROOT/pcc/pcc-check" | cut -d' ' -f1)"
  echo "v3 records $(sha256sum "$W/in/v3_records.jsonl" | cut -d' ' -f1)"; cat "$W/select.txt"; } > "$OUT/env.txt"
LEFT=$(( T0 + 19800 - $(date +%s) )); [ "$LEFT" -lt 60 ] && LEFT=60   # stop 330 min after start
echo "budget ${LEFT}s (units not reached are NOT_RUN)" >> "$OUT/env.txt"
export RULEPROOF_ACCOUNT=GHA
for p in 0 1; do
  if [ "${ID%%-*}" = ext ]; then
    ( cd "$INF" && timeout "$LEFT" python3 exp_certify_ext.py --from "M=$W/from.jsonl" --part "$p" \
        --records "$W/in/v3_records.jsonl" --rules "$RULES" --models "$MODELS" --out "$W/out_$p" ) > "$W/log_$p.txt" 2>&1 &
  else
    [ -s "$W/units_$p.jsonl" ] || { mkdir -p "$W/out_$p"; continue; }
    ( cd "$INF" && timeout "$LEFT" python3 exp_certify_least_scope2.py --units "$W/units_$p.jsonl" \
        --records "$W/in/v3_records.jsonl" --rules "$RULES" --models "$MODELS" --out "$W/out_$p" --timeout 1800 ) > "$W/log_$p.txt" 2>&1 &
  fi
done
wait || true
echo "end $(date -u +%FT%TZ)" >> "$OUT/env.txt"
for p in 0 1; do
  f="$W/out_$p/least_records.jsonl"; mkdir -p "$W/out_$p"; [ -f "$f" ] || : > "$f"
  cp "$f" "$W/pack/records_part$p.jsonl"; [ -d "$W/out_$p/saved" ] && cp -r "$W/out_$p/saved" "$W/pack/saved_part$p"; cp "$W/log_$p.txt" "$W/pack/log_part$p.txt" 2>/dev/null || : > "$W/pack/log_part$p.txt"
  echo "part $p records $(wc -l < "$f") tracebacks $(grep -c Traceback "$W/pack/log_part$p.txt" || true)" >> "$OUT/env.txt"
done
( cd "$W/pack" && find . -type f | LC_ALL=C sort | xargs sha256sum ) >> "$OUT/env.txt"
tar -C "$W/pack" -czf "$W/res.tgz" .
openssl rand -hex 32 > "$W/k2"
openssl enc -aes-256-cbc -pbkdf2 -salt -pass "file:$W/k2" -in "$W/res.tgz" -out "$OUT/res.tgz.enc"
openssl pkeyutl -encrypt -pubin -inkey "$INF/e6_actions/results_pub.pem" -pkeyopt rsa_padding_mode:oaep -in "$W/k2" -out "$OUT/key.enc"
rm -rf "$W"
