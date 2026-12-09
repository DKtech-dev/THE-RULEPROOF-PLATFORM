#!/bin/sh
# Compile everything from scratch and record the log in build.log.
cd "$(dirname "$0")" || exit 1
{
  echo "# RuleProof formal kernel build -- $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  coqc --version
  echo "\$ make clean && make check && make all"
  make clean && make check && make all
  status=$?
  echo "exit status: $status"
} > build.log 2>&1
cat build.log
exit $status
