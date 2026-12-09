#!/usr/bin/env bash
# E13 amendment A2: e13_gen.js with seed prefix "E13/A2" and scenario S1 only, on one input.
#   e13_a2_gen.sh BUNDLE MODELS INPUT_JSONL OUTDIR
set -euo pipefail
H=$(cd "$(dirname "$0")" && pwd); T=$(mktemp -d)
sed -e 's#`E13/v1|#`E13/A2|#' -e "s#\['S1', s1, s1.length ? inp.n : 1\], \['S2', uiOrder, inp.n\]#['S1', s1, s1.length ? inp.n : 1]#" "$H/e13_gen.js" > "$T/e13_a2_gen.js"
grep -q 'E13/A2|' "$T/e13_a2_gen.js" && ! grep -q "'S2', uiOrder" "$T/e13_a2_gen.js" || { echo "patch failed" >&2; exit 2; }
node "$T/e13_a2_gen.js" --bundle "$1" --models "$2" --inputs "$3" --out "$4"
