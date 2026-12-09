# Reproduction guide (RULEPROOF INFINITY)

## Requirements

- Python 3.13 with the repository's dependencies (`pip install -e .[dev]`) and PyYAML 6.0.4. Every
  registered run used Python 3.13.18. CI tests Python 3.10–3.14.
- Node 22 and TypeScript 6.0.2, only for the real-generator experiments (E9, E12, E13).
- Coq 8.18.0.
- OCaml 4.14 (`ocamlopt`).
- Optional: z3, used by some OMEGA cross-checks.

## 1. Proofs

```bash
make -C formal check
```

```bash
make -C formal
```

Compare with `formal/build-infinity.log`:

- every `Print Assumptions` in `AuditPcc.v`, `NoLeast.v`, `ClassAbs.v` (Proposition A) and
  `NoLeastLetters.v` (Theorem W for `contains 'ab'`) must say "Closed under the global
  context";
- `make check` must report no Admitted/admit/Axiom/Parameter/Abort.

`theories/PccExtract.vo` regenerates `pcc/extracted/pcc_checker.ml` and `pcc_checker.mli`.
The committed copies must be identical:

```bash
git diff --exit-code pcc/extracted
```

Do not run `formal/build.sh`. It rewrites `formal/build.log`, which belongs to the submitted
artifact.

## 2. Checker

```bash
make -C pcc
```

```bash
python -m pytest -q tests/test_pcert.py
```

The tests check that:

- toy robust, least and evadable claims are VERIFIED;
- a certificate with a bisimulation entry removed is REJECTED;
- a forged invariant is REJECTED;
- a broken class table is MALFORMED.

`pcc/pcc-check FILE` prints `VERIFIED <claim>` (exit 0), `REJECTED <claim>` (exit 1) or
`MALFORMED <reason>` (exit 2). The format is documented at the top of `pcc/driver.ml`.

## 3. Corpora

Clone the pinned corpora into a directory `EXT`. They are not redistributed.

| Repository | Commit |
|---|---|
| SigmaHQ | `9688134317a26242bf6e3a1a047e2a4451fcd648` |
| ArgFuscator.net | `aeca415b04f40246232bb3c37798f54664c5c940` |
| AMIDES | `f39c808` |
| SigmaHQ release `r2026-07-01` (E0-R only) | `552f3fee420e` |

## 4. OMEGA universal run (input to INFINITY)

See `experiments/robustness/README.md`. The INFINITY runs read
`$OUT/universal/universal_records.jsonl`.

## 5. Certification (E1) and least repairs (E2)

```bash
python experiments/infinity/exp_certify.py --mode robust \
  --records $OUT/universal/universal_records.jsonl \
  --rules $EXT/sigma/rules/windows/process_creation --models $EXT/argfuscator/models \
  --out $OUT/cert --timeout 900
```

```bash
python experiments/infinity/exp_certify.py --mode least \
  --records $OUT/universal/universal_records.jsonl \
  --rules $EXT/sigma/rules/windows/process_creation --models $EXT/argfuscator/models \
  --out $OUT/least_e2 --timeout 900 --order small --closure
```

`--closure` adds E3: an exact closure decision, and when that exceeds its budget, the certified
one-sided refutation (EXPERIMENT_REGISTRY E3).

```bash
python experiments/infinity/summarize.py --cert $OUT/cert --least $OUT/least_e2 \
  --records $OUT/universal/universal_records.jsonl \
  --out experiments/infinity/data --label "..."
```

`--records` splits H4 by OMEGA's own P3 claim.

R2-3 impact (verdicts before and after the multi-flip fix, on common cells):

```bash
python experiments/infinity/scripts/compare_v2_v3.py V2.jsonl V3.jsonl experiments/infinity/data/r23_impact.json
```

- Runs are resumable: finished keys are skipped.
- Each pair runs in a forked worker capped at 5 GiB (`RLIMIT_AS`) with a hard timeout.
- To keep a certificate file for independent checking, use `certify.certify_group(...,
  keep=PATH)`.
- Before each certificate the producers run `pcert.check_wf`, an independent re-check of
  Proposition A's conditions. A violation raises `WFError`, which the record reports as an
  error, never as a verdict.

## 6. Checking a certificate by hand

```bash
pcc/pcc-check cert.pcc
```

Read the result together with `docs/infinity/FORMAL_CONTRACT.md`:

- §3.4: what a VERIFIED claim means;
- §5: what you must trust to read it as a statement about a Sigma rule and ArgFuscator.

## 7. Model v4 runs (V4-R, V4-C, E12-O)

The frozen code is not edited. The v4 semantics is patched in at run time by
`experiments/infinity/model_v4/exp_redecide_v4.py` (`apply_patches`).

```bash
cd experiments/infinity/model_v4
python exp_redecide_v4.py robust  --records $OUT/universal/universal_records.jsonl --rules $RULES --models $MODELS --out $OUT/v4r --timeout 240
python exp_redecide_v4.py witness --records $OUT/universal/universal_records.jsonl --rules $RULES --models $MODELS --out $OUT/v4r
python exp_certify_v4.py --records $OUT/v4r/first_token_records.jsonl --rules $RULES --models $MODELS --out $OUT/v4c --timeout 900 [--chars]
python e12o_order.py --v3 $OUT/universal/universal_records.jsonl --v4r $OUT/v4r/first_token_records.jsonl --rules $RULES --models $MODELS --out $OUT/e12o/order_records.jsonl
```

## 8. Runs on GitHub-hosted runners (E9, E12, E6-A2, E0-R, E2-v4)

Each workflow in `.github/workflows/` starts only when its `RUN_REQUEST` file changes on the
integration branch:

| Experiment | Workflow | Trigger file |
|---|---|---|
| E9 | `windows-validation.yml` | `experiments/infinity/windows_validation/RUN_REQUEST` |
| E12 | `t25-conformance.yml` | `experiments/infinity/t25_conformance/RUN_REQUEST` |
| E6-A2 | `e6-decide.yml` | `experiments/infinity/e6_actions/RUN_REQUEST` |
| E0-R | `e0r.yml` | `experiments/infinity/e0r_actions/RUN_REQUEST` |
| E2-v4 | `e2v4.yml` | `experiments/infinity/e2v4_actions/RUN_REQUEST` |

- Each workflow clones the pinned sources itself and pushes its results to
  `results/t25`, under a directory named after the run id.
- Every shard script runs the same way on any Linux host:
  `bash experiments/infinity/<exp>_actions/run_shard.sh SHARD RULES MODELS OUT`.
- The records of E6-A2, E0-R and E2-v4 hold rule-level verdicts. They are encrypted on the
  runner to `experiments/infinity/e6_actions/results_pub.pem`, so a reproducer uses their own
  key pair:
  1. Generate an RSA key pair.
  2. Replace `results_pub.pem` with the public key.
  3. Decrypt each shard: for E6-A2,
     `experiments/infinity/e6_actions/decrypt.sh SHARD_DIR KEY.pem > records.jsonl`; for E0-R and
     E2-v4, decrypt `key.enc` with
     `openssl pkeyutl -decrypt -pkeyopt rsa_padding_mode:oaep`, then `res.tgz.enc` with
     `openssl enc -d -aes-256-cbc -pbkdf2`, and untar.
- Each shard's `env.txt` records the plaintext SHA-256 values.
- Analysis:
  - E6: `experiments/infinity/e6_actions/merge_compare.py`;
  - E12: `experiments/infinity/t25_conformance/aggregate.py RUN_DIR`;
  - E0-R: C's `e0r_strata.py compare`.

## 9. Real-generator realisability (E13)

1. Build the bundle:
   `experiments/infinity/windows_validation/gen_variants/build_bundle.sh <argfuscator>/src bundle.js`.
   Its SHA-256 must be `f307b855f465bf54e46cdad8bd2f89a865d548d9f02018ffe60da54ae4805e56`.
2. Run the three steps:

```bash
python experiments/infinity/e13/e13_capture.py --records $OUT/universal/universal_records.jsonl --rules $RULES --models $MODELS --out capture.jsonl
python experiments/infinity/e13/e13_check.py prep --capture capture.jsonl --models $MODELS --out inputs.jsonl --n 500
node experiments/infinity/e13/e13_gen.js --bundle bundle.js --models $MODELS --inputs inputs.jsonl --out gen
python experiments/infinity/e13/e13_check.py check --capture capture.jsonl --outputs gen/e13_outputs.jsonl --rules $RULES --models $MODELS --out e13_records.jsonl --json e13_summary.json
```

## 10. From a number in the paper to its evidence

`coordination/TRACEABILITY.md` lists, for every number:
- the registry entry;
- the record file and its SHA-256;
- the code version and the analysis script.
