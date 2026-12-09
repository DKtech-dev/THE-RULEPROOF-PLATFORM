#!/usr/bin/env bash
# E6 decide (amendment E6-A2): one shard of the baseline decisions, then encrypt the records.
#   run_shard.sh SHARD SIGMA_RULES_DIR ARGFUSCATOR_MODELS_DIR OUT_DIR [JOBS]
# The records file is encrypted (AES-256-CBC, random key wrapped with RSA-OAEP to
# results_pub.pem) because it holds rule-level verdicts (R39). Only the ciphertext, the wrapped
# key, the plaintext's SHA-256 and environment facts are written to OUT_DIR.
set -euo pipefail
K=$1; RULES=$2; MODELS=$3; OUT=$4; JOBS=${5:-4}
HERE=$(cd "$(dirname "$0")" && pwd); INF="$HERE/.."
W=$(mktemp -d); mkdir -p "$OUT"
python3 -c "import json,os
n=0; lim=int(os.environ.get('PAIRS_LIMIT','100000'))
for l in open('$HERE/pairs.jsonl'):
    r=json.loads(l)
    if r['shard']==$K and n<lim:
        n+=1; print(json.dumps({k:r[k] for k in ('rule','title','tool')}))" > "$W/pairs.jsonl"
echo "shard $K: $(wc -l < "$W/pairs.jsonl") rule-tool pairs" | tee "$OUT/env.txt"
{ echo "start $(date -u +%FT%TZ)"; echo "nproc $(nproc)"; lscpu | grep 'Model name' || true
  python3 --version; python3 -c 'import yaml;print("PyYAML",yaml.__version__)'
  echo "code $(git -C "$HERE" rev-parse HEAD)"; } >> "$OUT/env.txt"
( cd "$INF" && python3 exp_baselines.py --mode decide --records "$W/pairs.jsonl" --rules "$RULES" \
    --models "$MODELS" --out "$W/res" --jobs "$JOBS" --timeout 240 ) > "$OUT/log.txt" 2>&1 || echo "decide exit $?" >> "$OUT/env.txt"
echo "end $(date -u +%FT%TZ)" >> "$OUT/env.txt"
R="$W/res/baseline_decide_records.jsonl"; [ -f "$R" ] || : > "$R"
echo "records $(wc -l < "$R") sha256 $(sha256sum "$R" | cut -d' ' -f1)" >> "$OUT/env.txt"
openssl rand -hex 32 > "$W/k"
openssl enc -aes-256-cbc -pbkdf2 -salt -pass "file:$W/k" -in "$R" -out "$OUT/records.jsonl.enc"
openssl pkeyutl -encrypt -pubin -inkey "$HERE/results_pub.pem" -pkeyopt rsa_padding_mode:oaep -in "$W/k" -out "$OUT/key.enc"
{ grep -E "baseline rules to decide|decided,|^done" "$OUT/log.txt" | sed 's/; skipped.*//' | tail -3; echo "traceback lines $(grep -c Traceback "$OUT/log.txt" || true)"; } > "$OUT/log_tail.txt"
rm -f "$OUT/log.txt"; rm -rf "$W"
