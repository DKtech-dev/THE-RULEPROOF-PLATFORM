#!/usr/bin/env bash
# Decrypt every shard of one GitHub-hosted run that uses res.tgz.enc + key.enc (E0-R, E2-v4,
# E12-O A1) into a PRIVATE directory. Never write the output inside the public repository.
#   actions_decrypt_all.sh RUN_DIR PRIVATE_KEY OUT_DIR
set -euo pipefail
RUN=$1; KEY=$2; OUT=$3; mkdir -p "$OUT"
case "$(cd "$OUT" && pwd)" in "$(git rev-parse --show-toplevel 2>/dev/null || echo /nonexistent)"*) echo "refusing: OUT is inside the repository" >&2; exit 2;; esac
for d in "$RUN"/shard-*; do
  s=$(basename "$d"); mkdir -p "$OUT/$s"; cp "$d/env.txt" "$OUT/$s/" 2>/dev/null || true
  if [ ! -f "$d/res.tgz.enc" ]; then echo "$s: no res.tgz.enc" >&2; continue; fi
  k=$(mktemp); openssl pkeyutl -decrypt -inkey "$KEY" -pkeyopt rsa_padding_mode:oaep -in "$d/key.enc" -out "$k"
  openssl enc -d -aes-256-cbc -pbkdf2 -pass "file:$k" -in "$d/res.tgz.enc" | tar -xz -C "$OUT/$s"; rm -f "$k"
  # env.txt states "records <n> sha256 <hex>" for the shard's record file
  exp=$(grep -oE 'records [0-9]+ sha256 [0-9a-f]{64}' "$OUT/$s/env.txt" | awk '{print $4}' || true)
  rec=$(ls "$OUT/$s"/*_records.jsonl 2>/dev/null | head -1 || true)
  if [ -n "$exp" ] && [ -n "$rec" ]; then
    [ "$(sha256sum "$rec" | cut -c1-64)" = "$exp" ] || echo "$s: SHA-256 mismatch against env.txt" >&2
  else echo "$s: no record hash to check" >&2; fi
done
echo "decrypted $(ls -d "$OUT"/shard-* | wc -l) shards into $OUT"
