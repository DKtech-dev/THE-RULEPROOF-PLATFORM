#!/usr/bin/env bash
# Decrypt one shard's records:  decrypt.sh SHARD_DIR PRIVATE_KEY.pem > records.jsonl
set -euo pipefail
k=$(openssl pkeyutl -decrypt -inkey "$2" -pkeyopt rsa_padding_mode:oaep -in "$1/key.enc")
openssl enc -d -aes-256-cbc -pbkdf2 -pass "pass:$k" -in "$1/records.jsonl.enc"
