# Result provenance: which code produced which results (audit, 2026-12-05)

Purpose: stale and corrected results must not be mixed. Each result set below lists:

- the code that produced it;
- the fixes it includes;
- what it may be used for.

Fix identifiers: R2-1 (SNFA `$` bridge), R2-3 (multi-character flip gadget, OMEGA soundness),
R2-4 (exp_certify profile index), R3-1 (portable-regex whitelist). They are described in
ADVERSARIAL_REVIEW.md.

## How the code version was established

- **Records written from now on.** Every `exp_certify` record carries `code_version` (git commit,
  plus `+dirty` for uncommitted changes in `src/`, `experiments/`, `pcc/`), from commit after
  `dc83507`. Certificates built since `9afd614` carry `wf_checked`, and since `dc83507`
  `csft_checked`.
- **Earlier runs.** Established from launch times against commit times, and for v3 from the
  bytecode cache. `src/ruleproof/__pycache__/sfa.cpython-313.pyc` was compiled at 08:33:28 from
  `sfa.py` as modified at 08:33:19, which already contained the R2-3 fix (identical size to the
  committed fix `d9ade17`, 08:36:54). v3 was launched at 08:36:06.
- **OMEGA code since v3 started.** No file used by OMEGA (`src/ruleproof/{sfa,universal,
  argfuscator,argfuscator_global,obf_repair,robustness,matcher,regex}.py`,
  `experiments/robustness/*`) has changed since `d9ade17`. Policy: **OMEGA code is frozen until
  every v3 stage has finished**, because later stages (cross-check, recall, exact, six-modifier
  and regular ablations) start new processes and import the code current at that time.

## Result sets

| Result set (scratch path) | OMEGA code | Fixes included | Use | Status |
|---|---|---|---|---|
| `out/univ_all` (768 pairs, earlier OMEGA campaign) | before R2-1 | none | E4 input only (regex dialect of emitted hardened rules does not depend on soundness) | Verdicts **void** (L24); not reported as verdicts |
| `out/v2` partial (315 of 768 pairs) | `a7177d4`-era | R2-1 for re-run pairs only | E1 (pre-fix), E2 input, R2-3 impact comparison; labelled "pre-R2-3" everywhere | Verdicts **void** as OMEGA results (L24); EVADABLE verdicts are re-derived exactly by E2 |
| `out/v3` (running) | `d9ade17` OMEGA code | R2-1, R2-3 | E0 (the only OMEGA verdicts reported) | Valid |
| `out/cert` (E1 on v2) | exp_certify before and after R2-4; pcc-check rebuilt mid-run (native max/min; proofs unchanged) | R2-4 (8 pairs re-run) | E1 pre-fix result | Valid as labelled; no `check_wf`/`check_csft` |
| `out/cert_v3` pass 1 (22 pairs) | exp_certify at 09:18 | R2-4 | E1 on v3 | Valid. No `wf_checked`/`csft_checked` flags; to be re-certified with the checks |
| `out/cert_v3` passes ≥ 2 | current | R2-4, `check_wf`, `check_csft` | E1 on v3 | Valid |
| `out/least_e2` pairs 1–4 | before the E3 fallback and `check_wf`; pair 1 before the closure budget was lowered | — | E2 | Valid for E2; E3 fallback absent |
| `out/least_e2` after the 09:29 restart | `405fbb7` exp_certify, `check_wf` | E3 fallback | E2/E3 | Valid; no `csft_checked` (process started before it) |
| `experiments/infinity/data/backend_check.json` (E4) | portable_regex before R3-1 | — | **Superseded** by the R3-1 re-run (`out/backend_r3`) | Translation outcomes may include passed-through constructs R3-1 now refuses |
| `out/backend_r3` (running) | portable_regex at `3bc64f3` | R3-1 | E4 | Valid once complete |

## Rules for summaries

- E0 tables are built from `out/v3` only.
- E1 is reported separately for v2 (pre-fix) and v3.
- Any E1/E2 record without `csft_checked` is reported with that caveat, or re-run.
- The E4 numbers in the manuscript are replaced by the R3-1 re-run.
