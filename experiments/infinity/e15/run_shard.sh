#!/usr/bin/env bash
# E15 (registry): one runner = 3 parts of 60 (parts 3K, 3K+1, 3K+2), each a process of
# e15_single.py (model v3, scope (i), trimmed; 240 s and 3 GiB per decision). No decision starts
# 330 min after this script starts. Records are encrypted on the runner (R39).
#   run_shard.sh SHARD RULES_DIR MODELS_DIR OUT_DIR
set -euo pipefail
K=$1; RULES=$2; MODELS=$3; OUT=$4; NP=60
HERE=$(cd "$(dirname "$0")" && pwd); T0=$(date +%s); W=$(mktemp -d); mkdir -p "$OUT" "$W/pack"
DL=$(( T0 + 19800 ))
{ echo "shard $K: parts $((3*K)) $((3*K+1)) $((3*K+2)) of $NP"; echo "start $(date -u +%FT%TZ) deadline $(date -u -d @$DL +%FT%TZ)"
  echo "nproc $(nproc)"; lscpu | grep 'Model name' || true; free -g | sed -n 2p; python3 --version
  python3 -c 'import yaml;print("PyYAML",yaml.__version__)'; echo "code $(git -C "$HERE" rev-parse HEAD)"
  echo "frozen src/robustness diff vs ca9d24a: $(git -C "$HERE" diff --stat ca9d24a -- ../../../src ../../robustness 2>/dev/null | tail -1)"; } > "$OUT/env.txt"
for j in 0 1 2; do
  p=$((3*K+j))
  ( cd "$HERE" && timeout 20400 python3 e15_single.py --part "$p/$NP" --rules "$RULES" --models "$MODELS" \
      --out "$W/pack/e15_records_part$p.jsonl" --timeout 240 --mem-gib 3 --deadline "$DL" ) > "$W/part$p.log" 2>&1 &
done
wait || true
echo "end $(date -u +%FT%TZ)" >> "$OUT/env.txt"
for j in 0 1 2; do p=$((3*K+j)); f="$W/pack/e15_records_part$p.jsonl"; [ -f "$f" ] || : > "$f"
  echo "part $p: $(head -2 "$W/part$p.log" | tr '\n' ' ') records $(wc -l < "$f") done $(grep -c '^done' "$W/part$p.log" || true) tracebacks $(grep -c Traceback "$W/part$p.log" || true)" >> "$OUT/env.txt"
  cp "$W/part$p.log" "$W/pack/"; done
( cd "$W/pack" && sha256sum * ) >> "$OUT/env.txt"
tar -C "$W/pack" -czf "$W/res.tgz" .
openssl rand -hex 32 > "$W/k"
openssl enc -aes-256-cbc -pbkdf2 -salt -pass "file:$W/k" -in "$W/res.tgz" -out "$OUT/res.tgz.enc"
openssl pkeyutl -encrypt -pubin -inkey "$HERE/../e6_actions/results_pub.pem" -pkeyopt rsa_padding_mode:oaep -in "$W/k" -out "$OUT/key.enc"
rm -rf "$W"
