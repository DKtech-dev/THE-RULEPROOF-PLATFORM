#!/usr/bin/env bash
# E12-O amendment A1 (registry): one runner = 3 parts of 54 (parts 3K, 3K+1, 3K+2), each a
# process of e12o_order.py --rules-list (v4, scope (i) then (ii); decision 900 s, order check
# 3600 s per term, 4.5 GiB). No step starts 330 min after this script starts. Records are
# encrypted on the runner (R39).
#   run_shard.sh SHARD RULES_DIR MODELS_DIR OUT_DIR
set -euo pipefail
K=$1; RULES=$2; MODELS=$3; OUT=$4; NP=54
HERE=$(cd "$(dirname "$0")" && pwd); T0=$(date +%s); W=$(mktemp -d); mkdir -p "$OUT" "$W/pack"
DL=$(( T0 + 19800 ))
{ echo "shard $K: parts $((3*K)) $((3*K+1)) $((3*K+2)) of $NP"; echo "start $(date -u +%FT%TZ) deadline $(date -u -d @$DL +%FT%TZ)"
  echo "nproc $(nproc)"; lscpu | grep 'Model name' || true; free -g | sed -n 2p; python3 --version
  python3 -c 'import yaml;print("PyYAML",yaml.__version__)'; echo "code $(git -C "$HERE" rev-parse HEAD)"
  echo "rules.txt $(sha256sum "$HERE/rules.txt" | cut -d' ' -f1)"; } > "$OUT/env.txt"
for j in 0 1 2; do
  p=$((3*K+j))
  ( cd "$HERE/../model_v4" && timeout 20400 python3 e12o_order.py --rules-list "$HERE/rules.txt" --part "$p/$NP" \
      --rules "$RULES" --models "$MODELS" --out "$W/pack/order_records_part$p.jsonl" \
      --decide-timeout 900 --timeout 3600 --mem-gib 4.5 --deadline "$DL" ) > "$W/part$p.log" 2>&1 &
done
wait || true
echo "end $(date -u +%FT%TZ)" >> "$OUT/env.txt"
for j in 0 1 2; do p=$((3*K+j)); f="$W/pack/order_records_part$p.jsonl"; [ -f "$f" ] || : > "$f"
  echo "part $p: $(head -2 "$W/part$p.log" | tr '\n' ' ') records $(wc -l < "$f") done $(grep -c '^done' "$W/part$p.log" || true) tracebacks $(grep -c Traceback "$W/part$p.log" || true)" >> "$OUT/env.txt"
  cp "$W/part$p.log" "$W/pack/"; done
( cd "$W/pack" && sha256sum * ) >> "$OUT/env.txt"
tar -C "$W/pack" -czf "$W/res.tgz" .
openssl rand -hex 32 > "$W/k"
openssl enc -aes-256-cbc -pbkdf2 -salt -pass "file:$W/k" -in "$W/res.tgz" -out "$OUT/res.tgz.enc"
openssl pkeyutl -encrypt -pubin -inkey "$HERE/../e6_actions/results_pub.pem" -pkeyopt rsa_padding_mode:oaep -in "$W/k" -out "$OUT/key.enc"
rm -rf "$W"
