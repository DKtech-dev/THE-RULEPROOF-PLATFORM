#!/usr/bin/env bash
# Confirmatory runs of the 1.0.0rc3 validation (protocol: docs/benchmark-protocol.md).
# Every experiment runs sequentially at the current commit, which must be clean; nothing else
# should run on the machine, because E1 and the ablation measure time. Worst-case memory stays
# under 12 GB; the second certificate checker runs on a seeded sample of 1,000 certificates.
#
# Usage: experiments/run_confirmatory.sh SIGMA_REPO OUT_ROOT [STEP...]
#   STEP: tests e1 e10 e11 e12 e13 e14 classify e15 e16 oracle e18 checker2 ablation
#   (default: all, in that order). A finished step (its .done file exists) is skipped, so an
#   interrupted run resumes. SIGMA_REPO must be a full clone of SigmaHQ/sigma at ddf1d4f8.
# The RSAC benchmark step of the published run is not included: its hidden split is kept private
# so that it stays unseen by later versions (see docs/validation-confirmatory.md).
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
SIGMA=$1; ROOT=$2; shift 2
STEPS=${*:-tests e1 e10 e11 e12 e13 e14 classify e15 e16 oracle e18 checker2 ablation}
COMMIT=$(git rev-parse HEAD)
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "refusing: tracked files are modified; confirmatory runs need a clean commit" >&2; exit 2
fi
OUT="$ROOT/$COMMIT"; mkdir -p "$OUT"
PY=${PYTHON:-$PWD/.venv/bin/python}
RSIGMA=${RSIGMA:-rsigma}
{ echo "commit $COMMIT"; echo "sigma $(git -C "$SIGMA" rev-parse HEAD)"; date -u +%FT%TZ; uname -a; nproc
  $PY -c 'import sys,z3;print(sys.version);print("z3",z3.get_version_string())'
  $PY -m pip freeze; } > "$OUT/environment.txt" 2>&1

step() {  # step NAME COMMAND...
  local name=$1; shift
  [ -f "$OUT/$name.done" ] && { echo "skip $name"; return; }
  echo "== $name $(date -u +%T)"
  local t0; t0=$(date +%s)
  "$@" > "$OUT/$name.log" 2>&1
  echo "$(( $(date +%s) - t0 ))" > "$OUT/$name.done"
}

for s in $STEPS; do case $s in
  tests)    step tests $PY -m pytest -q -n 8 -p no:cacheprovider ;;
  e1)       step e1  $PY experiments/exp_corpus.py "$SIGMA/rules" "$OUT/e1.json" --workers 5 --rule-seconds 3 ;;
  e10)      step e10 $PY experiments/exp_history_partition.py "$SIGMA" "$OUT/e10o.jsonl" \
                       --pairs-from experiments/data/e10-pairs-rc2.jsonl.gz --workers 5 ;;
  e11)      step e11 $PY experiments/exp_overlap.py "$SIGMA/rules" "$OUT/e11.json" ;;
  e12)      step e12 $PY experiments/exp_mutations.py "$SIGMA/rules" "$OUT/e12.json" --rules-count 100000 ;;
  e13)      step e13 $PY experiments/exp_redundancy.py "$SIGMA/rules" "$OUT/e13.json" --workers 4 ;;
  e14)      step e14 $PY experiments/exp_certificates.py "$SIGMA/rules" "$OUT/e14.json" --workers 4 ;;
  classify) step classify $PY experiments/exp_classify_undetermined.py "$OUT/e10o.jsonl" "$OUT/e10o-classified-v2.json" \
                       --markdown "$OUT/e10o-classified-v2.md"
            step coverage $PY experiments/exp_coverage_definitions.py "$SIGMA" "$OUT/e10o.jsonl" "$OUT/coverage-definitions.json" ;;
  e15)      step e15 $PY experiments/exp_proxy_error.py "$SIGMA" "$OUT/e10o.jsonl" "$OUT/e15.json" ;;
  e16)      step e16 $PY experiments/exp_rsigma_replay.py "$SIGMA" "$OUT/e10o.jsonl" "$OUT/e16-v2.json" \
                       --rsigma "$RSIGMA" --sample 600 ;;
  oracle)   step oracle-z3 $PY independent/oracle/run_corpus.py "$SIGMA/rules" "$OUT/oracle-corpus-z3.json" \
                       --engine z3 --timeout 5 --procs 3 --mem-gb 2
            step oracle-cvc5 $PY independent/oracle/run_corpus.py "$SIGMA/rules" "$OUT/oracle-corpus-cvc5enum.json" \
                       --engine cvc5,enum --timeout 5 --enum-time 10 --procs 3 --mem-gb 2 ;;
  e18)      step e18-corpus $PY experiments/exp_oracle_differential.py corpus "$SIGMA" "$OUT/oracle-corpus-z3.json" \
                       "$OUT/oracle-corpus-cvc5enum.json" "$OUT/e18-corpus.json"
            step e18-history $PY experiments/exp_oracle_differential.py history "$SIGMA" "$OUT/e10o.jsonl" \
                       "$OUT/e18-history.jsonl" --procs 4 --mem-gb 2
            step e18-summary $PY experiments/summarize_oracle_differential.py "$OUT/e18-history.jsonl" \
                       "$OUT/e18-history-summary.json" ;;
  checker2) step checker2 $PY independent/certificate-checker/run_history.py "$SIGMA" "$OUT/e10o.jsonl" \
                       "$OUT/checker2.jsonl" --procs 4 --sample 1000
            step forge $PY independent/certificate-checker/forge_semantic.py "$SIGMA" "$OUT/e10o.jsonl" \
                       "$OUT/forge-semantic.json" --sample 500 --procs 4 ;;
  ablation) step ablation experiments/ablation.sh "$SIGMA/rules" "$OUT/ablation" 5 ;;
  *) echo "unknown step $s" >&2; exit 2 ;;
esac; done
$PY scripts/summarize_confirmatory.py "$OUT" --out "$OUT/validation-confirmatory.md"
echo "done: $OUT"
