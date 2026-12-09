# Experiment registry (RULEPROOF INFINITY)

Each experiment is registered before it runs, with its denominators. Results are filled in
only from the output files named, never estimated. Outputs that contain third-party data
(SigmaHQ rule text, AMIDES commands, ArgFuscator models) stay out of the repository; only
summaries are committed.

**Pinned inputs** (same as OMEGA):

| Input | Commit |
|---|---|
| SigmaHQ | `9688134` |
| ArgFuscator | `aeca415` |
| AMIDES | `f39c808` |

**Compute:** one container with 4 cores and 15 GB. Each worker is limited by `RLIMIT_AS`:
3 GiB in E0 (`exp_universal.py`, `MEMORY_LIMIT`) and 5 GiB in the certification and repair
experiments (`exp_certify.py`, `MEMORY`). (Corrected 2026-12-06 after internal review 1, W2.7: this
line had said 5 GiB for all.)

## E0: OMEGA universal pipeline (finishing the earlier campaign)

- **Command.** `run_all.sh` (scratchpad), which runs `exp_universal.py --modifiers all
  --jobs 3 --timeout 240`, then the six-modifier and regular ablations, the exact summaries,
  the cross-check, recall and sensitivity.
- **Denominator.** 768 (rule, tool) pairs from SigmaHQ `process_creation` whose rules mention
  a tool that ArgFuscator models. Each pair is run on every profile, in both domains.
- **Status.** Running. 83 of 768 pairs were done at 07:20 UTC, at about 2 pairs per minute.
  The run may end before it completes. Incomplete runs are reported as incomplete.
- **Note on R2-1 (soft end-of-line defect in the SNFA bridge, fixed 2026-12-05).** The
  `universal-all` stage was started before the fix, and its forked workers keep the old module.
  Only rules with a `$` in a `|re` value are affected: 3 rules, 3 of the 768 pairs
  (`csc_susp_dynamic_compilation`, `csc_susp_parent`, `reg_dumping_sensitive_hives`). They were
  re-run with the fixed bridge under the same settings (`--modifiers all --timeout 240`,
  `--only <rule>`); those records supersede the pipeline's records for the three pairs. Later
  stages (cross-check, ablations) start new processes and use the fixed bridge.
  **Outcome** (`experiments/infinity/data/eolfix_rerun.json`): fixed bridge: csc dynamic
  compilation EVADABLE/EVADABLE, csc parent ROBUST/ROBUST, reg hives EVADABLE/EVADABLE (all /
  trimmed). Where an old-bridge record under the current model exists (the two csc pairs), the
  verdicts are identical. The defect changed no verdict that could be compared.

- **v3 universal decisions with ablations (scope (i); completed 2026-12-06 07:42 UTC).**
  Corrected 2026-12-06 after a denominator audit (A1, below). The first version of this table,
  committed at 07:43 UTC (d78bb26), reported profile-level counts without their denominator, and stated a
  cross-domain sum (1,438) as if it were one cohort.

  **Cohort and units.**
  - 768 (rule, tool) pairs. Each pair has one record per run, and each run has 768 unique
    records: no duplicates, no retries left in the file, no missing verdicts.
  - 744 pairs have one profile, 3 have two and 21 have three. That gives 813
    (rule, tool, profile) units per domain, in each of the three runs.
  - Every unit has exactly one verdict per domain: ROBUST, EVADABLE, UNDETERMINED, TIMEOUT
    (240 s per unit) or ERROR.
  - Each row of table (a) sums to 813. Its ROBUST + EVADABLE + UNDETERMINED is 768, 782 or 787
    only because TIMEOUT differs between attackers. That the full-attacker sum equals 768 is a
    coincidence.

  **(a) Profile-level verdicts, denominator 813 units per domain.**

  | Attacker | Domain | ROBUST | EVADABLE | UNDET. | TIMEOUT | ERROR | Total |
  |---|---|---|---|---|---|---|---|
  | all 10 modifiers | trimmed | 257 | 457 | 54 | 31 | 14 | 813 |
  | all 10 modifiers | all | 254 | 474 | 44 | 27 | 14 | 813 |
  | six | trimmed | 258 | 463 | 61 | 17 | 14 | 813 |
  | six | all | 255 | 477 | 52 | 15 | 14 | 813 |
  | regular | trimmed | 281 | 463 | 43 | 12 | 14 | 813 |
  | regular | all | 270 | 483 | 34 | 12 | 14 | 813 |

  "Six" is CharacterInsertion, FilePathTransformer, OptionCharSubstitution, QuoteInsertion,
  RandomCase and Sed. "Regular" is CharacterInsertion, OptionCharSubstitution, QuoteInsertion
  and RandomCase (the summaries' `modifiers` fields).

  **(b) Pair-level verdicts, denominator 768 pairs per domain.** A pair is EVADABLE if any of
  its profiles is; ROBUST if all are; INCOMPLETE if none is EVADABLE and one is TIMEOUT or
  ERROR; UNDETERMINED otherwise (`exp_universal.py`).

  | Attacker | Domain | ROBUST | EVADABLE | UNDET. | INCOMPLETE | Total |
  |---|---|---|---|---|---|---|
  | all 10 | trimmed | 245 | 439 | 44 | 40 | 768 |
  | all 10 | all | 242 | 453 | 38 | 35 | 768 |
  | six | trimmed | 246 | 445 | 50 | 27 | 768 |
  | six | all | 243 | 456 | 43 | 26 | 768 |
  | regular | trimmed | 269 | 444 | 32 | 23 | 768 |
  | regular | all | 258 | 461 | 26 | 23 | 768 |

  The summaries' top-level `timeouts: 0` and `errors: 0` count whole-pair worker failures,
  not unit verdicts. None occurred.

  **ERROR units.** The same 14 units in each domain, identical in all three runs:
  - 6 are MemoryError at the 3 GiB per-worker limit: powershell (2), schtasks (1) and curl (3)
    units;
  - 8 are ValueError: 6 recorded as "ValueError: null" (regsvr32 3, cscript, powershell,
    wscript) and 2 as "ValueError: unsup", truncated in the record (the arp and ping units of
    the obfuscated-IP rule).
  - (Corrected 2026-12-06, challenge CH-B-5. A recounted all three runs and got exactly B's
    numbers; the earlier text said 7 and 7. The total of 14 and the identity across runs were
    right.)

  **(c) Paired comparison of the same units: the full attacker against a weaker one.** A unit
  is jointly decided if both runs gave ROBUST or EVADABLE.

  | Weaker attacker | Domain | Units | Jointly decided | R→R | E→E | E(full)→R(weaker) | R(full)→E(weaker) |
  |---|---|---|---|---|---|---|---|
  | six | trimmed | 813 | 712 | 257 | 455 | 0 | 0 |
  | six | all | 813 | 726 | 254 | 472 | 0 | 0 |
  | regular | trimmed | 813 | 711 | 257 | 445 | 9 | 0 |
  | regular | all | 813 | 725 | 254 | 467 | 4 | 0 |

  - The earlier "1,438 jointly decided units" was 712 + 726 summed over both domains. It is not
    a subset of the 768 pairs. Likewise "13" was 9 trimmed + 4 all.
  - **Monotonicity (post hoc).** The weaker attackers' modifiers are subsets of the full
    attacker's, so R(full)→E(weaker) must be 0. It is 0 in all four comparisons.
  - **Full against six.** Every jointly decided unit agrees. Shorthands, UrlTransformer, Regex
    and ReorderArgs changed no decided verdict. They do add timeouts (31 against 17, trimmed).
  - **Full against regular.** 9 trimmed and 4 all-domain units are EVADABLE under the full
    attacker but ROBUST under the regular one. Their evasions need FilePathTransformer or Sed.
  - Units not jointly decided (trimmed, against six): 53 UNDET./UNDET., 17 TIMEOUT/TIMEOUT,
    14 ERROR/ERROR, 7 TIMEOUT/EVADABLE, 6 TIMEOUT/UNDET., 2 EVADABLE/UNDET., 1 UNDET./EVADABLE,
    1 TIMEOUT/ROBUST (total 101 = 813 − 712). The other comparisons are in the audit output.

  **Provenance.**
  - The records carry no code version (the frozen `exp_universal.py` does not write one).
  - From the logs:
    - The full run started at 08:36:06 UTC. The container was reclaimed around 14:07–14:22,
      and the run resumed at 16:21:51 with `resume_universal.py`. That resume kept 564
      completed pairs and recomputed the in-flight ones.
    - The six run started at 22:45:54 and the regular run at 04:12:26.
  - Every repository module the decision imports is byte-identical at d9ade17, at ca4e553 (the
    HEAD at resume) and at the current HEAD (`git diff` empty).
  - One gap: d9ade17, which contains the R2-3 fix to `sfa.py`, is timestamped 08:36:54, 48 s
    after the full run started.
  - **Audit A1 (completed 2026-12-06 ~08:15 UTC; `experiments/infinity/audit_e0_redecide.py`;
    code 2d7c25ab6053, clean).** Every ROBUST unit of the full run (511: 257 trimmed, 254 all)
    was re-decided with HEAD under scope (i) and the same 240 s budget.
    - **511 of 511 reproduced as ROBUST.** No other verdict, no timeout, no error.
    - Median 0.01 s, max 197 s.
    - So the recorded ROBUST verdicts do not depend on whether the R2-3 fix was in the working
      tree at 08:36:06.
    - EVADABLE verdicts were not re-decided: each was confirmed by replaying its witness
      through the generator model (457 of 457 CONFIRMED, trimmed).
  - All rows above are scope (i). E10 gives the effect of scope (ii) on the full attacker's
    ROBUST verdicts.

- **L29 stratification of table (a)** (post hoc, after CH-B-7; `experiments/infinity/stratify_l29.py`).
  - A rule "has a CommandLine atom" if a detection key names the CommandLine field, or if a
    selection is a keyword list.
  - 406 rules: 351 with such an atom (581 units), 55 without (232 units).
  - In every run and both domains, all 232 units without an atom are ROBUST, and no other verdict
    occurs among them. These verdicts are trivial: the command-line language is Σ*.
  - Units with a CommandLine atom (denominator 581):

  | Attacker | Domain | ROBUST | EVADABLE | UNDET. | TIMEOUT | ERROR |
  |---|---|---|---|---|---|---|
  | all 10 | trimmed | 25 | 457 | 54 | 31 | 14 |
  | all 10 | all | 22 | 474 | 44 | 27 | 14 |
  | six | trimmed | 26 | 463 | 61 | 17 | 14 |
  | six | all | 23 | 477 | 52 | 15 | 14 |
  | regular | trimmed | 49 | 463 | 43 | 12 | 14 |
  | regular | all | 38 | 483 | 34 | 12 | 14 |

  - This matches A's independent CH-B-7 recount (232 + 25 ROBUST, trimmed, full attacker).
  - Units are clustered: 581 units come from 351 rules. The manuscript reports these counts, not
    rates with intervals (CH-B-6).

## E4: backend dialects of hardened rules (G17)

- **Command.** `experiments/infinity/backend_check.py --records <universal_records.jsonl>`, in a
  venv with pySigma 2.4, its Splunk, Elasticsearch, Kusto and SQLite backends, google-re2 and
  pcre2.
- **Unit.** Every hardened rule in the records, and every `|re` value in it.
- **Measures:**
  - pySigma load and conversion, as emitted and after portable translation;
  - translation outcome per regex: validated on all surrogate-free strings, validated only on
    the trimmed domain (`\Z` → `$`), not portable, or invalid;
  - compilation in Python (`re.ASCII`), RE2 and PCRE2;
  - search agreement of each engine with Python `re.ASCII` on sample strings (random words of
    the regex's search language, single-character mutations, and trailing-newline variants;
    surrogate-free only);
  - a sanity check that Python `re.ASCII` agrees with RuleProof's automaton on the same samples.
- **Prediction.** Emitted rules fail in pySigma (R2-2). Validated translations load, and they
  agree with the reference in RE2 and PCRE2 on every sample.
- **Sampler defect found in the trial.** The first trial counted 2,337 of 72,055 samples as
  RE2/PCRE2 disagreements. Each one was a sample containing a lone surrogate, which RE2 cannot
  encode; the exception had been counted as a disagreement. Such strings are outside the
  declared scope. The sampler now drops them, and engine exceptions are counted separately.
- **Result** (`experiments/infinity/data/backend_check.json`; 258 hardened rules, 1,814 regexes):
  - *As emitted.* pySigma 2.4 loads 7 of 258 rules (251 fail: RE2 rejects `\u`). RE2 compiles 5
    of 1,814 regexes; PCRE2 compiles 1,792 (22 "range out of order") and disagrees with the
    reference on 508 of 627,592 samples, all on strings ending in a newline where the reference
    does not match (PCRE's `\Z` matches before a final newline).
  - *Portable.* 1,813 of 1,814 regexes translate and validate (1,456 on all surrogate-free
    strings, 357 only on the trimmed domain). One is not portable (inline group syntax), and
    1,812 translations compile in Python, RE2 and PCRE2. 257 of 258 rules are fully translated and
    convert with the Splunk, Kusto and SQLite backends. (Corrected 2026-12-06, challenge CH-B-4:
    this text had kept the pre-R4-1 counts 1,814, 1,457 and 258; the data file had 257.) Lucene converts 9: pySigma's Lucene translator rejects `\x` escapes in classes.
    RE2 and PCRE2 agree with the reference on all 537,256 samples each (re-run 2026-12-05 after the R4-1 fix, translator `c1e3a16`; the R3 run gave the same counts of compiled translations and no disagreement).
  - *Reference check.* Python `re.ASCII` agrees with RuleProof's automaton on all 634,458
    samples.
  - **Prediction met** for pySigma (emitted fails) and RE2/PCRE2 (portable agrees on every
    sample). Not met for Lucene conversion.

- **Restart after R2-3 (2026-12-05, about 09:10 UTC).** E1 exposed an unsound over-approximation
  of multi-character case flips in OMEGA (ADVERSARIAL_REVIEW R2-3). The running `universal-all`
  stage (315 of 768 pairs, all computed with the defect) was stopped, its partial records kept as
  `out/v2/universal/universal_records.partial_buggy_gadget.jsonl`, and the pipeline restarted
  from the start with both fixes into `out/v3` (`run_all_v3.sh`, code at the commit that fixes
  R2-3). Only v3 records count for E0.

## E1: certification of ROBUST verdicts

- **Command.** `experiments/infinity/exp_certify.py --mode robust --domain trimmed`.
- **Unit.** Each (rule, tool, profile) with an OMEGA ROBUST verdict in the trimmed domain,
  certified one realisable assignment group at a time.
- **Outcomes per pair:**
  - CERTIFIED: every group VERIFIED by `pcc-check`, or INFEASIBLE by the solver.
  - NOT_CERTIFIED: some group has a τ⁺ counterexample that is spurious, or has no original.
  - UNSOUND?: some τ⁺ counterexample is an exact generator counterexample, which would
    falsify OMEGA.
  - Errors: timeout, memory.
- **Budget.** 900 s and 5 GiB per pair, one job.
- **Prediction (H1, H2).** All pairs CERTIFIED or resource-limited; zero UNSOUND?.

**Result on the pre-R2-3 records** (`experiments/infinity/data/certify_summary.json`, key
`robust`). Input: the 148 (rule, tool, profile) pairs with an OMEGA ROBUST verdict in the trimmed
domain among the 315 v2 records computed before the R2-3 fix. All 148 completed, with no timeout
or memory error.
- **133 CERTIFIED.** 160 assignment groups, each VERIFIED by `pcc-check`. Certificates: median
  3.1 MB, max 17.1 MB. Checking: median 11.3 s, p90 31.7 s, max 128.5 s. Invariants: median
  10,049 entries.
- **15 UNSOUND?** (10.1%). Each has one group with a τ⁺ counterexample that the exact generator
  confirms (`EXACT`). All 15 involve one rule, across 13 tools (three curl
  profiles): finding F1 (rule identity and mechanism withheld from the current tree pending the author's disclosure decision; see `docs/infinity/DISCLOSURE_READINESS.md`). They are the R2-3 defect: a filter value whose multi-character case
  flip the unsound gadget missed. OMEGA's ROBUST verdict was wrong on these 15 pairs.
- 8 pairs first certified the wrong profile (R2-4). They were re-run after the fix and are
  included above.
- **H1 met** for the 133 pairs. **H2 refuted** for the pre-fix records: 15 of 148 ROBUST verdicts
  were unsound. The cause was found and fixed (R2-3). Whether H2 holds after the fix requires
  E1 on the v3 records, which had not run when this was written.

**Note on the checker binary during E1.** While E1 was running, `pcc-check` was rebuilt after
two changes: extraction directives mapping `Nat.max`/`Nat.min` to OCaml's native functions,
and exit code 3 for resource errors. The checking functions and their Coq proofs are
unchanged. Unary `max`/`min` had made checking slow, and deep recursion overflowed the stack
on large certificates. Pairs checked before and after the rebuild are comparable. Only the
verdict line is recorded per pair, not the certificate, so earlier pairs were not re-checked.

**Note on the checker binary during E1 on v3.** On 2026-12-05, while E1 on the v3 records
was running, `pcc-check` was rebuilt again to add PCC 2 (`CharStage.v`). The PCC 1 checking
functions are extracted from the same unchanged Coq definitions. The new binary gives the same
verdict as the old one on every review certificate and on the PCC 1 test suite. E1 on v3 keeps
producing PCC 1 certificates.

- **Result on v3 (complete, 2026-12-05 18:56 UTC).**
  - **Every** ROBUST (rule, tool, profile) verdict of v3 E0 was certified: 257 of 257 records
    (a census of every ROBUST unit; the interval first given here, Clopper–Pearson 98.6–100%, is
    withdrawn per CH-B-6), covering 278 of 278 assignment groups, each VERIFIED
    robust by `pcc-check`.
  - No COUNTEREXAMPLE, NOT_CERTIFIED, UNSOUND? or error.
  - Wall-clock per record: median 16.1 s, maximum 327 s (900 s budget).
  - Certificates are class level (PCC 1). E1c re-certifies them at character level (PCC 2).

## E1c: character-level re-certification (PCC 2)

Registered 2026-12-05, before any E1c result was computed. A two-pair smoke run of the
pipeline (3 groups, all VERIFIED robust_c) is not part of the denominators.

- **Question.** Do the E1 certificates also pass when the checker itself decides the conditions
  of Proposition A and derives the class transducers from the character stages? E1 relies on
  two Python re-checks (`check_wf`, `check_csft`) for these.
- **Command.** `experiments/infinity/exp_certify.py --mode robust --domain trimmed --chars`
  on the v3 records, after E0 (v3) and E1 on v3 complete.
- **Unit.** Every (rule, tool, profile) pair that E1 on v3 reports CERTIFIED, certified again
  with PCC 2 certificates. Same 900 s and 5 GiB budget.
- **Measures.**
  - per pair, the PCC 2 verdict: CERTIFIED / NOT_CERTIFIED / UNSOUND? / error;
  - every disagreement with E1, each examined;
  - PCC 2 versus PCC 1 certificate size and checking time per group.
- **Denominator.** All E1-v3 CERTIFIED pairs. If compute runs out, the pairs actually run are
  reported as a prefix in E1's record order, together with the number not run.
- **Prediction.** Every pair CERTIFIED (the Python re-checks already pass on all of them).
  Checking time within a small factor of PCC 1.
- **What a PASS shows.** For those pairs, items 2 and 3 of FORMAL_CONTRACT §3.5 are discharged
  by the verified checker. The character stages and the flip table remain the model's claim.
- **Result (completed 2026-12-06 00:44 UTC, code 9073340ecb86; scope (i)).**
  - 257 of 257 pairs CERTIFIED (95% CP [98.6, 100]%). All 278 groups VERIFIED robust_c by the
    extracted checker, with both conditions checked inside it.
  - No disagreement with E1.
  - Pair wall-clock: median 46 s, max 548 s.
  - Certificates: median 3.3 MB, max 57.8 MB, about the size of PCC 1 (ratio median 1.01,
    max 1.11).
  - Checking: median 29.6 s, max 291 s, about 3 times PCC 1 (ratio median 3.05, max 9.41).
    The prediction holds.
  - Scope note (R6-1): these certificates are for scope (i). PCC 2 for scope (ii) is queued
    (E1-ii, `--chars`).
- **Status.** Complete.

## E2: least repairs of EVADABLE pairs

- **Command.** `exp_certify.py --mode least --domain trimmed --timeout 1800`.
- **Unit.** Each EVADABLE (rule, tool, profile), assignment group by group.
- **Measures:**
  - `least` certificate verdict;
  - sizes (source, image and least automata) and certificate bytes;
  - build and check times;
  - `hardened_contains_least` (H4; must be true);
  - `hardened_equals_least` (H5), with an avoidable-expansion witness (a class word rendered
    with representative characters, truncated to 200 characters).
- **Profiling note.** `[rule withheld].yml` / addinutil /
  profile 0 was profiled before the run. Image sizes per stage were 164, 164, 1230, 2924,
  7159, 6871, 8879, 46196, 62846 and 62798 states. The chain took about 110 s. The original
  400 s budget was not enough for the full task, so the budget was raised to 1800 s.
- **Producer defect fixed before E2.** The first least-mode producer wrote embedding
  invariants (q, {2q}) that were not ε-closed. The checker correctly REJECTED them as soon as
  the rule automaton had ε-edges, as on the 53 MB addinutil certificate. The fix,
  `pcert.embedding_inv`, closes each entry. A regression test checks that the naive
  invariant is REJECTED and the closed one VERIFIED.
- **Checking cost.** That certificate, about 126k automaton states, took more than 10 minutes
  to check with unary `max`/`min`. With the native functions it takes 216 s.
- **Scope.** The full EVADABLE set does not fit the available compute (L19). The first attempt
  in record order timed out at 1800 s on its first pair (addinutil, under a load of about 8 on 4
  cores). The registered run therefore uses `--order small` (fewest modelled modifiers first,
  then OMEGA's decision time) with 900 s per pair and `--closure` (E3), and reports how many
  pairs it attempted. **The sample is biased towards small instances; results do not
  generalise to the large pairs.**
- **Input.** The 185 EVADABLE (trimmed) pairs in the 315 pre-R2-3 records (v2 partial).
  EVADABLE verdicts are re-derived exactly and do not depend on R2-3. The hardened rules in those
  records were checked for P3 with the R2-3 defect, so H4 (hardened ⊇ least) is a direct test of
  whether that defect left hardened rules that are not robust.
- **Restart of E2 (attempt 2).** In attempt 1 the smallest pair (fltmc) died with a MemoryError
  in the E3 closure step, after its least repair had been built and VERIFIED; the error report
  itself could not be sent, so nothing was recorded. A trace of that pair: least repair 12,432
  states, certificate 4.0 MB, `VERIFIED least` in 17.6 s, hardened ⊇ least true, hardened = least
  false; then the closure chain on the least repair exhausted 5 GiB. Changes before attempt 2:
  each completed step is kept and reported on timeout or memory errors; the hardened
  comparison runs before the closure; the closure has its own budget (100,000 product
  configurations per stage, lowered from 400,000 after the first pair still exhausted 5 GiB) and reports `least_closed: null` with the reason when it is
  exceeded.

**Progress of attempt 2** (same summary file, key `least`; still running when written):
- *fltmc (Sysmon rule).* One group. Least repair 12,432 states. `VERIFIED least` in 18.9 s.
  Hardened ⊇ least: true; hardened = least: false. The closure then exhausted memory. This pair
  ran before the closure budget was lowered.
- *fltmc (filter-driver rule).* One group INFEASIBLE, three `VERIFIED least` (6.3 to 15.3 s,
  certificates 1.6 to 3.0 MB). Hardened = least: false in all three. Hardened ⊇ least: false in
  two groups. OMEGA itself had reported P3 false for this hardened rule (a filter-entry
  counterexample), so these misses are expected and are not new defects. The closure exceeded
  its 100,000-configuration budget in all three groups (E3 undecided).
- H4 therefore has to be split by OMEGA's P3 claim (`hardened_contains_least_by_omega_p3`). So
  far: P3 claimed, 1 of 1 group contains the least repair; P3 not claimed, 1 of 3.

**E2 result: merged census of the 457 trimmed EVADABLE units (model v3, scope (i); recorded
2026-12-07 by A, the coordinator, after every shard was final).**
- **Settings (frozen plan `E2_SHARD_PLAN_v1.json`, SHA-256 `ed4dc53a…7466`).** `--mode least
  --domain trimmed --order small --timeout 900 --closure --save-least`, on the 457 units of the
  v3 records (`a2c61b3a…`), in plan order (fewest modelled modifiers first). A ran positions
  0–174; B1, B2 (B) and C1, C2 (C) ran the rest, each on its own host.
- **Merge** (`merge_e2_shards.py --a-commit 9073340`, every check of the plan passed). Inputs: A's
  records (`e6bd58ab…`, 175) and the shard records at their owners' published hashes (B1
  `676715f6…`, B2 `9beac632…`, C1 `31f539d4…`, C2 `61164464…`). 457 of 457 units merged, 0 not
  run, 0 overrun records, 0 problems. Merged file (private) SHA-256
  `96834b867082fbc774a5280650d98992332251c2a29d715a56162ddd42f7f7b7`.
- **Unit classes** (`experiments/infinity/e2_tally.py`, using the pre-registered `unit_class` of
  E2-v4; estimand "certified within the registered budget", per the censoring clarification):

  | Class | Units | Note |
  |---|---|---|
  | CERTIFIED (every group `VERIFIED least` or INFEASIBLE, at least one VERIFIED) | **159** (34.8%; 112 of 306 rules) | all REPAIRED; none already robust, as expected for EVADABLE units |
  | NO_FEASIBLE_GROUP | 0 | |
  | RESOURCE_LIMITED | 298 | 258 unit timeouts (900 s), 37 MemoryError (5 GiB per worker), 3 checker out-of-memory (`exit=-6`) |
  | OTHER_ERROR, NOT_RUN | 0, 0 | |

  So 34.8% ≤ share with a certified least repair ≤ 100%: every unit that is not certified ran out
  of a resource, and none failed for another reason. By shard (plan order, so later shards hold
  larger units): A 72/175, B1 27/71, B2 17/71, C1 21/70, C2 22/70.
- **Groups.** 270 `VERIFIED least`, 161 INFEASIBLE (solver, trusted, L13), 3 checker
  out-of-memory.
- **H4, hardened ⊇ least, per VERIFIED group, split by OMEGA's P3 claim for the pair.**
  - P3 claimed true: **119 of 119 groups** (97 units) contain the least repair. So the R2-3 defect
    left no hardened rule that P3-claims robustness but misses a least-repair word, on every unit
    where the comparison ran.
  - P3 claimed false: 51 contain it, 59 do not. Expected: OMEGA already reported these hardened
    rules as not robust.
  - P3 undecided: 4 do not contain it; 37 groups have no hardened rule to compare.
- **H5, hardened = least.** 14 of the 119 P3-true groups (the hardened rule is already least);
  105 are strictly larger (avoidable expansion recorded). 38 of the 110 P3-false groups.
- **E3 closure of the least repair (budget 100,000 configurations per stage).** Decided in 19 of
  270 groups: 17 not closed under τ⁺ (the one-shot least repair is not robust against iteration),
  2 closed; 251 over the budget.
- **R-v4-1.** 4 of the 457 units lie on the four R-v4-1 profiles: 1 CERTIFIED, 3
  RESOURCE_LIMITED. The certified one is excluded from repair claims (L32).
- **Reading.** A v3 result. Least repairs are certified for a third of the evadable units within
  900 s and 5 GiB; resources, not failures, bound the rest. The G1f census (E2-v4) is the primary
  repair result under v4.

## E3: one-shot versus iterated attacker

- **Question.** For each certified least repair H, is H closed under τ⁺ (T7)? If so, H is also
  the least repair against an attacker who may re-apply the generator.
- **Method.** E3 runs inside E2 (`--closure`). There are two steps.
  1. *Exact.* Build the chain on H with a budget of 100,000 product configurations per stage,
     then decide τ⁺(H) ⊆ H. This decides closure either way.
  2. *One-sided fallback* (added 2026-12-05 after every exact attempt exceeded the budget).
     Sample 30 words w of τ⁺(L) with a seeded generator, and decide exactly whether
     τ⁺({w}) ⊆ H. On the first failure, trace the witness back through the inverted class
     transducers and write an `evadable` certificate of H against itself. The extracted checker
     verifies it, and `evadable_ok` then proves that H is not τ⁺-closed (by Proposition A, at
     character level too). If every sample passes, E3 is **undecided** for that group; this is
     not evidence of closure beyond the samples.
- **Prediction.** None registered: whether ArgFuscator's stages compose idempotently is open.
- **Status.** The fltmc pairs ran before the fallback existed: exact closure exceeded the budget
  in all their groups. E2 was restarted with the fallback at the fifth pair (resume keeps
  finished pairs).

## E5: case-semantics sensitivity (attacker-model fidelity, G15)

- **Question.** How many verdicts depend on RandomCase's multi-character mappings, whose execution
  equivalence on Windows is doubtful (L25)?
- **Method.** Re-decide pairs with a one-to-one case model: `toUpperCase`/`toLowerCase`
  restricted to the mappings that yield exactly one character, with every multi-character
  mapping removed. Compare with the v3 verdicts under the faithful model on the same pairs.
- **Prediction.** Few verdicts change. Those that do are EVADABLE → ROBUST or UNDETERMINED on
  rules whose filters contain letters reachable by a multi-character upper-casing.
- **Status.** Registered 2026-12-05; not yet run.
- **Execution (added 2026-12-06, commit 515f309, before any E5 result).**
  - Runs on A's host, queued behind A's E2 shard. It starts when that process stops at its
    plan boundary.
  - Command: `exp_case_sensitivity.py --records <v3 universal_records.jsonl> --jobs 1
    --timeout 240`, the same 240 s budget as E0.
  - Denominator: the v3 full-attacker records, non-ROBUST units only, as the script documents
    (removing behaviours cannot break ROBUST).
  - Outputs are private (unit level). Only aggregate transition counts are published, stratified
    by L29.
  - Relation to E12 amendment A2: domain D4 removes commands that *contain* a character with a
    multi-character upper case. E5 keeps such commands but makes those characters caseless. The
    two measures are reported separately.
- **Result** (A's host, finished 2026-12-07 08:42 UTC; code `0ad9e57` for 523 records, then
  `712cc203` for the last 4 after the container restarted at 08:25 UTC, resumed from the
  records file; `out/e5/case_sensitivity_records.jsonl` `9d3478c21a474260…`, private, 527 pairs).
  Removed mappings: flip 76, upper 102, lower 1. Faithful (v3) → one-to-one, per unit:

  | Domain | EVADABLE→EVADABLE | EVADABLE→ROBUST | EVADABLE→UNDET. | UNDET.→EVADABLE | UNDET.→ROBUST | TIMEOUT→EVAD./ROB./UNDET. | unchanged others |
  |---|---|---|---|---|---|---|---|
  | trimmed | 445 | 8 | 4 | 9 | 5 | 3 / 3 / 5 | ROBUST 4, UNDET. 40, TIMEOUT 20, ERROR 14 |
  | all | 462 | 8 | 4 | 9 | 7 | 4 / 1 / 7 | ROBUST 1, UNDET. 28, TIMEOUT 15, ERROR 14 |

  - The prediction held: 12 of 457 trimmed evasions (2.6%) depend on multi-character mappings.
  - Movements out of UNDETERMINED or TIMEOUT follow from the smaller attacker, a smaller
    problem. They are not reinterpreted as faithful-model verdicts.
  - L29 stratification: every changed unit is in the non-trivial stratum (it has a
    `CommandLine` atom, since it was EVADABLE, UNDETERMINED or TIMEOUT under the faithful
    model). The trivial stratum has no non-ROBUST units, so E5 does not touch it. The changed
    units' rules stay private (R39).

## E6: research baselines (G23)

Registered 2026-12-05, before any baseline result was computed.

- **Question.** Does decided, certified hardening (OMEGA, and the least repair where E2 has one)
  give something that the countermeasures a defender would otherwise use do not? If so, at what
  cost in false positives?
- **Detectors** (one per v3 rule × tool pair):
  - **B0 original.** The SigmaHQ rule as written.
  - **B1 windash everywhere.** SigmaHQ's own countermeasure. `windash` is added to every
    `CommandLine` string item (not `re`, not `base64*`) that has a `-` or `/`.
  - **B2 generic normalisation.** After Handley, Paxson and Kreibich's traffic normalisation:
    a fixed normaliser N1 applied to the event and to the rule values. It does the following:
    - folds every character to its single-character NFKC and case equivalents (simple
      Unicode case mappings);
    - maps Unicode dash punctuation (category Pd), U+2212 and the slash look-alikes U+2044,
      U+2215 and U+FF0F to one class with `-` and `/`;
    - deletes `"` and `^`;
    - collapses runs of whitespace.

    It is compiled exactly into a Sigma rule over the raw event: `contains v` becomes the regex
    for N1^-1(Σ* N1(v) Σ*). So the detector is the same object that the decision procedure and
    the matcher evaluate.
  - **B3 model-informed normalisation.** N2_tool: the same construction, but every set is taken
    from the tool's ArgFuscator profiles. That is: the union of the CharacterInsertion
    characters, `"` if QuoteInsertion is used, the OptionCharSubstitution characters, and the
    single-character JavaScript case mappings if RandomCase is used. N2_tool knows exactly what
    OMEGA's hardening knows about the character-level modifiers. It knows nothing about the
    token-level ones (Shorthands, FilePathTransformer, Sed, Regex, ReorderArgs, UrlTransformer).
  - **B4 AMIDES misuse classifier** (Uetz et al.). The authors' code (commit f39c808) and their
    configuration `train_misuse_svc_rules.json`: a linear SVC on TF-IDF over comma-separated
    tokens, trained on the public SOCBED training split and the rule filters. Two operating
    points:
    - scaled score ≥ 0.5, which is the SVM boundary;
    - the zero-false-positive threshold on the SOCBED validation split, which is the most
      favourable point for the classifier.
  - **H OMEGA hardened rule** (v3 records, P1 and P3 proved), and **ρ** the least repair where
    E2 has one.
- **Measures.**
  - **(a) Decided verdicts** under τ⁺ (ROBUST / EVADABLE with a replayed witness / UNDETERMINED
    / TIMEOUT / ERROR) for B0, B1, B2 and B3, decided by the same `universal_robustness`
    procedure (frozen OMEGA code, called and not modified), per profile and domain. B4 is a
    classifier, so it has no decision procedure and gets no verdict.
  - **(b) Detection** of obfuscated real attack commands. The population is that of the recall
    experiment: AMIDES Match events that the original rule matches and that invoke the pair's
    tool; obfuscations are built forwards through the exact per-stage images and replayed by the
    independent re-implementation. Every detector is evaluated on the same samples.
  - **(c) False positives** on SOCBED benign events: the validation split for every detector,
    and also the full public sample for the rule-based ones.
  - **(d)** The 5 public AMIDES `Evasion_Cmdline` events.
- **Denominators.**
  - all v3 pairs, for (a);
  - every sampled and replayed variant, for (b);
  - 350 and 701 benign events, for (c);
  - 5 events, for (d).
- **Predictions.**
  - B1 stays EVADABLE wherever QuoteInsertion, CharacterInsertion or any token-level modifier
    applies.
  - B2 removes some quote and caret evasions but stays EVADABLE for most pairs.
  - B3 is ROBUST for some pairs whose profiles use only character-level modifiers, at a
    false-positive cost that grows with the size of the insertion set.
  - B4 detects many variants but has no guarantee; its misses are not predictable in advance.
  - H is ROBUST by construction wherever P3 holds.
- **Fairness and limits.**
  - The normalisers are compiled exactly, not approximated, so a B2 or B3 EVADABLE verdict is
    not an artefact of our encoding.
  - Multi-character case and NFKC mappings (for example U+FB05) are not representable by a
    character normaliser. They are left out of N1 and N2 and recorded.
  - B4 is trained on the small public SOCBED sample, not on the authors' full private data. Its
    numbers therefore do not reproduce the AMIDES paper and must not be read as the classifier's
    best case.
  - Only 5 public evasion events exist.
- **Status.** Registered; driver `experiments/infinity/exp_baselines.py`. Runs after E0 (v3)
  completes, so that it uses the corrected verdicts.

### E6 amendment A1: false positives on DARPA OpTC benign telemetry (L27)

Registered 2026-12-05, while the first OpTC day was still streaming and before any detector was
evaluated on OpTC data.

- **Why.** The SOCBED benign sample is small (102 distinct command lines, 54 of them also in the
  training split), so 0 false positives on it is consistent with a true rate of up to 3.6 %
  (L27). OpTC is larger, independent of AMIDES, SOCBED and SigmaHQ, and comes from an
  enterprise network rather than a testbed script.
- **Source.** "Corrected version of the DARPA OpTC dataset", doi:10.57745/UXCWOC (CC-BY 4.0;
  the original was released by DARPA under Distribution Statement A). Only the benign collection
  period, 2019-09-16 to 2019-09-22, is used; the red-team days 23–25 September are refused by
  the extractor. Each day's archive is streamed and checked against its published MD5; the
  archive itself is never stored.
- **Events.** eCAR `PROCESS`/`CREATE` events with a non-empty `command_line`, deduplicated on
  (Image, ParentImage, CommandLine, User). `\Device\HarddiskVolume1\` is mapped to `C:\`.
  Extractor: `experiments/infinity/scripts/optc_benign_extract.py`.
- **Field coverage.** eCAR has no `OriginalFileName`, `Product`, `Description`, `Hashes` or
  `IntegrityLevel`. A selection on such a field cannot match, so false positives of rules (and
  hardened rules) that need one are under-counted. The number of pairs affected is reported,
  and those pairs are also reported separately.
- **Detectors.** B0, B1, B2, B3, H and ρ (where E2 has one), evaluated by the repository matcher
  on every distinct event; B4 at both operating points on the AMIDES-normalised command line.
- **Measures and denominators.**
  - per detector, the number of pairs with at least one false positive, over all v3 pairs;
  - per detector, distinct matched events over all distinct events, and matched occurrences over
    all occurrences (the `count` field);
  - the number of hosts on which a matched event occurs;
  - the days used, with their MD5 checks. Every day that is started is reported, including
    days that fail.
- **Predictions.** B0 has few false positives (the SigmaHQ rules are tuned for this). B1 adds
  few. B2 and B3 add more, growing with the insertion set. H adds false positives where its
  `windash`-like classes or deleted characters widen common values. B4 at the 0.5 boundary has
  the most.
- **Limits.** One enterprise, Windows 10, 2019. The benign period was not guaranteed free of
  administrative activity that a SOC would itself flag; a match is a false positive by the
  dataset's labelling, not by manual triage. No event is inspected individually in the public
  record; only aggregate counts are published (CC-BY attribution in the report).
- **Status.** Registered. Runs with E6 after E0 (v3) completes.
- **Days (added 2026-12-05 12:20 UTC, before any detector was evaluated on OpTC data).** All
  seven benign days are extracted, one after another, starting with 2019-09-16. The analysis
  uses every day whose MD5 matches. Days that fail or are not reached are reported as such.
- **Gap closed (2026-12-05 13:30 UTC).**
  - `exp_certify.py --mode least --save-least DIR` now stores each group's least repair: the
    certificate's class table, the NFA H and the group's cubes.
  - `least_match.py` decides ρ on events: B0, or the event's group has a saved H and its
    CommandLine is in L(H).
  - `exp_optc_fp.py --least DIR --least-records FILE` adds detector R for every unit whose
    feasible groups all have a VERIFIED least repair. Other units are counted as incomplete,
    never evaluated in part.
  - Smoke test (not part of any denominator): 2 fltmc rules (v2 E2 smoke repairs, v3 records)
    on OpTC 2019-09-16. The pipeline ran end to end and both units were evaluated; no event of
    that day matched.
  - E2 on v3 must therefore be run with `--save-least`.
- **Implementation gap (recorded 2026-12-05, now closed, see above).** `exp_optc_fp.py` evaluates B0–B3, H and B4. It
  does not yet evaluate ρ. ρ is an automaton per selection group (E2 output), not a Sigma rule,
  so evaluating it needs a matcher that substitutes L(ρ) for the group's command-line condition.
  This waits for E2 on v3. If it is not built, ρ's false positives are reported as not measured;
  they are not inferred from H.

**E6-A1 incident and re-run (recorded 2026-12-07).**
- *What happened.* The first full run started on 2026-12-06 at about 15:00 UTC: 7 OpTC days, all
  768 v3 records, detectors B0–B3 and H. It completed the rule-based detectors (768 of 768
  records, 2,258 detectors, 57,799 s). It then exited at the B4 step, because the AMIDES package
  was not importable from the interpreter used (`ModuleNotFoundError: amides`). The driver wrote
  its summary only at the end, so no result of that run was saved. No number from it exists or
  is reported.
- *Driver changes* (`exp_optc_fp.py`; detection logic, events, detectors and measures unchanged):
  - each detector's result is checkpointed as it is computed, and reloaded on restart only if
    the events' fingerprint matches;
  - the summary is written before B4;
  - a B4 failure is recorded in the summary as an error instead of aborting the run.
- *Re-run.* The same arguments, with the AMIDES virtual environment's interpreter (Python
  3.13.18, the same version as before), on A's host at low priority.
- *Smoke test, not in any denominator.* Two records on one day. The checkpoint resumed all 9
  detectors, and B4 was computed.

**E6-A1 ρ pass (registered 2026-12-07, after the re-run finished and before any ρ result
exists; time is the commit's).**
- *What happened.* The re-run reused the first run's arguments. The first run started before
  E2 on v3 had finished, so neither run was given `--least`, and the re-run's summary has no
  detector R (`rho: null`). Its B0–B3, H and B4 results are complete and are reported as they
  are.
- *Pass.*
  - `exp_optc_fp.py`, unchanged, on the same 7 days, with:
    - a copy of the re-run's checkpoint (`26d243dc…`; resumed only if the events' fingerprint
      matches, so every B0–B3 and H result is reused, not recomputed);
    - `--least` over the saved least repairs of all five E2 v3 shards;
    - `--least-records` set to the merged E2 file (`96834b86…`).
  - The saved repairs come from:
    - A: `out/least_v3/saved`, 176 files;
    - B1 and B2 from B's evidence branch, and C1 and C2 from C's evidence branch.
    - Each shard's `least_records.jsonl` matches its published hash (B1 `676715f6…`,
      B2 `9beac632…`, C1 `31f539d4…`, C2 `61164464…`).
    - 362 files, no name collisions.
  - No `--amides-model`, so B4 is not recomputed; B4 comes from the re-run.
- *Measures.*
  - R as registered in amendment A1: units whose every feasible group is `VERIFIED least`, so
    159 are expected, the CERTIFIED units of the merged E2 result.
  - The pass's summary reports B0–B3 and H again. They must equal the re-run's, or the
    difference is reported.
  - E14 pairs R with H on these records.
- *Attempt 1 (16:30–16:33 UTC, code `f292aef`): killed by the kernel's out-of-memory handler*
  (exit 137, 12.7 GB resident). `least_match.load_dir` unpickles all 362 saved repairs at once,
  before any unit is evaluated. No ρ result was produced.
  - *Change:* `e6a1_rho_lazy.py` runs the same driver with a lazy `load_dir`, which loads one
    unit's repairs at a time: the same files, objects and unit order. The pass also runs under
    an 8 GB address-space cap, to protect the E2-v4 A2 processes on the same host.
  - Nothing else changes.
- *Attempt 2 (16:34 UTC, code `c8bd295`): stopped by A at about 19:40 UTC, before it finished.*
  - It held 1.1 GB. A sample of its stack (`py-spy`) showed 24 units evaluated after about
    3 h, so about 17 h more were needed.
  - It had no checkpoint. A container restart (one happened at 08:25 UTC) would have lost all
    of it, and the A2 retry (amendment A3) must not share the host with it.
  - No ρ result of attempt 2 was read or kept.
- *Attempt 3.* `e6a1_rho_shard.py` computes the same detector R:
  - the same events, checked against the checkpoint's fingerprint;
  - the B0 results read from the checkpoint;
  - the driver's unit filter;
  - the same `least_match.rho_flags` call per event.
  - The units are split into 3 parts by SHA-256 of the unit key. Each finished unit is
    appended to its part's file, so a restart resumes.
  - `aggregate` applies the driver's aggregation formula to R. As a check, it first recomputes
    B0–H from the checkpoint and must reproduce the E6-A1 summary exactly.
  - Dry run before any R value existed: the check passed, and the plan has 159 units, the
    CERTIFIED units of the merged E2 result.
  - The aggregate also reports, per unit, the events R adds over B0. R ⊇ B0 by construction,
    so nothing can be lost.
- *Attempt 3, memoisation (about 20:50 UTC).*
  - After 29 units, all three parts sat on units whose group test is slow: about 1 h for
    24,000 of 516,039 events.
  - A 20 s profile (`py-spy`) put 98.6% of the time in `robustness._atom_holds_on_event`,
    which runs an atom's automaton on one field of the event.
  - That function reads only the atom and `event[a.field]` (and whether the field is
    present). So `--memo` caches its result, or the `_Abstain` it raises, per (atom, field
    value), and the cache is cleared before each unit.
  - *Check.* Two units already finished without the memo were recomputed with it, from
    scratch. Both records are identical (matched list, undecided count, coverage).
  - The parts were restarted with `--memo` and resumed from their files (29 units kept). The
    units that were in progress started again.

**E6-A1 ρ pass result (attempt 3, A's host, 2026-12-07 19:41–21:29 UTC; with `--memo` from
20:49 at code `4d95989`).**
- *Records.* Part files `17b60884…`, `e17f0b42…`, `be97c5bf…`; summary `5956296b…` (all
  private).
- *Checks.* The formula check passed: B0–H recomputed from the checkpoint reproduce the
  E6-A1 summary exactly. 159 of 159 planned units were evaluated, 0 undecided.
- *R, all units.*
  - 159 units, 6 with ≥1 FP.
  - 2,572 FP distinct (summed), 118,916 occurrences.
  - 1,286 distinct events, max 256 hosts.
- *R, rules using only OpTC fields.* 55 units, 4 with ≥1 FP; 4 distinct, 4 occurrences.
- *Paired with B0.* On every unit, R flags exactly B0's events: 0 events added. R ⊇ B0 by
  construction, so 0 lost.
- *Reading.* The certified least repairs, like the hardened rules, cost no false positive on
  OpTC beyond the original rules', within the field-coverage caveat. The repairs are the v3
  least repairs (E2, v3); no v4 ρ is saved.

**E6-A1 result: B0–B3, H, B4 (re-run, A's host, 2026-12-07 00:03–16:27 UTC; ρ in the pass
above).**
- *Provenance.*
  - Started at code `3b36188`. After the container restart at 08:25 UTC it resumed at
    `712cc203` from the checkpoint (1,313 detectors reused).
  - The summary's `code_version` field (`239e3ca`) is HEAD when the summary was written.
  - `git diff 3b36188 239e3ca` is empty for the driver, `least_match.py`, `exp_baselines.py`,
    the extractor, `src/ruleproof` and `experiments/robustness`. So every detector ran the same
    code.
  - Elapsed 28,868 s after the resume.
  - Summary `optc_fp.json` `470ae07d…`, checkpoint `26d243dc…` (both private).
- *Data.* All 7 benign days, every MD5 check passed:
  - 516,039 distinct events, 13,316,326 occurrences;
  - up to 595 hosts a day;
  - 0 records skipped.
- *Field coverage.* 1,620 of 2,258 detector units need a field that eCAR lacks, so their false
  positives are under-counted (registered caveat). The subset whose rules use only OpTC fields
  is reported below.
- *False positives* (units: rules for B0–B2, (rule, tool) pairs for B3 and H; H only where
  OMEGA's hardening has P1 and P3 and a YAML):

  | Detector | Units | Units with ≥1 FP | FP distinct (summed over units) | FP occurrences | Distinct events matched by any unit | Max hosts |
  |---|---|---|---|---|---|---|
  | B0 | 406 | 13 | 1,953 | 83,822 | 1,945 | 584 |
  | B1 | 406 | 13 | 1,953 | 83,822 | 1,945 | 584 |
  | B2 | 405 | 13 | 1,953 | 83,822 | 1,945 | 584 |
  | B3 | 767 | 57 | 6,989 | 507,049 | 1,945 | 584 |
  | H | 274 | 5 | 6 | 6 | 3 | 1 |
  | *OpTC-fields-only subset:* B0 / B3 / H | 96 / 285 / 65 | 4 / 27 / 4 | 71 / 862 / 4 | 20,736 / 260,591 / 4 | 71 / 71 / 1 | 584 / 584 / 1 |

  - 0 undecided evaluations.
  - B4, the AMIDES misuse classifier on the normalised command line:

    | Threshold | FP distinct | FP occurrences |
    |---|---|---|
    | 0.5 | 255,651 (49.5%) | 4,715,939 (35.4%) |
    | zero-FP point on SOCBED, 0.4072 | 268,913 (52.1%) | 7,856,312 (59.0%) |
- *Paired check (same unit, post hoc, descriptive).*
  - On every one of the 274 H units, H matches exactly the events its original rule (B0)
    matches: 0 added, 0 lost.
  - Every B1, B2 and B3 unit likewise matches exactly its rule's B0 events (B1 406, B2 405,
    B3 767 units; 0 added, 0 lost).
  - B3's larger totals come only from its unit (one per (rule, tool) pair). On OpTC no
    baseline and no hardened rule adds a false-positive event over the original rule.
- *Predictions.*
  - B0 few, held: 13 of 406 rules.
  - B1 adds few, held: B1 adds none.
  - B2 and B3 add more: **not observed**. They add none.
  - H adds false positives through widened values: **not observed** on OpTC. H's 6 FPs are its
    rules' own.
  - B4 at 0.5 has the most, held. It is two orders of magnitude above every rule-based
    detector, and the SOCBED zero-FP point does not transfer to OpTC.
- *Reading.*
  - On one enterprise's benign week, the deployability cost of the hardened rules is zero
    measured false positives beyond the original rules', within the field-coverage caveat.
  - This bounds the cost; it does not show that the cost is zero elsewhere (L27).
  - B4's rate shows that the learned baseline's operating point does not transfer across
    environments.

### E6 amendment A2: execution of the decisions on GitHub-hosted runners (registered 2026-12-07 01:17 UTC, before the trigger)

- **Why.** The local run of the registered decisions (`--jobs 1`) had decided 400 of 1,418
  baseline rules after 52,820 s. At that rate the rest needs about 56 h, which runs past the
  coordinator handover (2026-12-09 12:00 UTC). One core of A's host was idle. A therefore did
  two things:
  - **Local run, continued.** Stopped at 2026-12-07 01:04 UTC and resumed by the driver's own
    resume (complete records kept) with `--jobs 2`. Same timeout of 240 s per decision.
  - **Actions run, new.** The same command on all 768 pairs (1,418 baseline rules), on 20
    GitHub-hosted `ubuntu-latest` runners: `.github/workflows/e6-decide.yml` and
    `experiments/infinity/e6_actions/` (`pairs.jsonl`, `run_shard.sh`).
- **Unchanged.**
  - `exp_baselines.py --mode decide --timeout 240`, detectors B1, B2, B3.
  - SigmaHQ `9688134`, ArgFuscator `aeca415`, PyYAML 6.0.4, Python 3.13.
  - 3 GiB per worker (`exp_universal.MEMORY_LIMIT`).
- **Execution.** 4 workers per runner (4 vCPU, 16 GiB). The pairs are split into 20 shards
  by a greedy balance on v3 decision time (`shard` field). The shard assignment cannot change
  a decision.
- **Primary.** The Actions run is the primary E6 (a) result if every shard completes, because
  every decision then ran on one type of host.
  - A shard that fails or hits the 350-minute job limit is reported as missing. Its pairs are
    then taken from the local run and marked as such.
  - The local run is a replication. A reports agreement on every decision present in both
    runs, per (detector, pair, profile, domain).
  - A decided verdict (ROBUST / EVADABLE / UNDETERMINED) that differs between the runs is a
    determinism failure and is reported as a finding.
  - Differences that involve TIMEOUT or ERROR are expected across hosts (the limit is
    wall-clock time). They are reported separately, and never as agreement.
- **Confidentiality (R39).** On the runner the records file is encrypted before anything
  leaves it: AES-256-CBC under a random key, and the key wrapped with RSA-OAEP to
  `e6_actions/results_pub.pem`. The private key is only in the private evidence repository.
  Only the ciphertext, the plaintext SHA-256, record counts, a progress tail and environment
  facts (CPU, Python, commit) are pushed, to `results/t25` under `e6/`.
- **Exposure before registration.** No E6 (a) result has been tabulated or looked at. While
  checking the file's last line at 01:04 UTC, A saw one record fragment (one profile verdict of
  one baseline rule). No count was computed.
- **Local replication paused** (2026-12-07 01:54 UTC, after 60 of the remaining 1,012). The
  host's load had reached about 7 on 4 cores. Other registered jobs there (E5, E12-O, E13)
  have wall-clock limits, which such a load would distort. The replication resumes with the
  same command once the load allows. The primary (Actions) run is unaffected.
- **Smoke test** (not in any denominator). `run_shard.sh` with `PAIRS_LIMIT=2` on A's host,
  followed by a decryption round trip with `decrypt.sh`.
- **Terms of use.** The repository is public. Actions minutes on public repositories cost
  nothing. The jobs run this project's own evaluation code.

**E6-A2 result: measure (a), decided verdicts of the baselines** (run 47728221314, trigger
23cf78d, 2026-12-07 01:19–04:14 UTC; written 2026-12-07 after all 20 shards completed).
- **Coverage.** 20 of 20 shards completed. That is 2,304 records (768 pairs × B1, B2, B3), and
  every shard's count and SHA-256 matches its runner's `env.txt`. No pair came from the local
  run. The merged records are private, SHA-256 `b000a463bc483043493aa94b2b8e576501fd3910b37dfa4bdddc6d2a85feb2cc`.
  Code `23cf78d`, model v3, scope (i), 240 s per decision, 3 GiB per worker.
- **Records.**
  - 1,418 baseline rules were decided.
  - 884 were textually identical to B0 and take B0's v3 verdict.
  - 2 were transform errors (counted as ERROR).
- **Table** (units are (rule, tool, profile); 581 units whose rules have a CommandLine atom;
  `experiments/infinity/e6_actions/table_a.py`). UNDETERMINED is split into refinement
  exhausted and memory.

  | Trimmed domain | ROBUST | EVADABLE | UNDET (refinement) | UNDET (memory) | TIMEOUT | ERROR | Rules with a ROBUST unit |
  |---|---|---|---|---|---|---|---|
  | B0 original | 25 | 457 | 49 | 5 | 31 | 14 | 7 |
  | B1 windash | 25 | 457 | 47 | 2 | 35 | 15 | 7 |
  | B2 generic normalisation | 96 | 190 | 74 | 6 | 201 | 14 | 71 |
  | B3 model-informed normalisation | 115 | 191 | 67 | 13 | 180 | 15 | 83 |

  | All domain | ROBUST | EVADABLE | UNDET (refinement) | UNDET (memory) | TIMEOUT | ERROR | Rules with a ROBUST unit |
  |---|---|---|---|---|---|---|---|
  | B0 | 22 | 474 | 39 | 5 | 27 | 14 | 6 |
  | B1 | 21 | 471 | 40 | 2 | 32 | 15 | 5 |
  | B2 | 60 | 297 | 53 | 6 | 151 | 14 | 41 |
  | B3 | 68 | 301 | 50 | 10 | 136 | 16 | 49 |

  The 232 units without a CommandLine atom are ROBUST under every detector (trivial, L29).
- **Censoring.** B2 and B3 time out on many units, because their compiled normalisers make
  large automata. Their ROBUST counts are lower bounds. In the trimmed domain:
  - B2: 96 ≤ ROBUST ≤ 377 (ROBUST + TIMEOUT + UNDETERMINED);
  - B3: 115 ≤ ROBUST ≤ 375.
  An EVADABLE count is final, because every EVADABLE verdict carries a replayed witness.
- **OMEGA's hardened rule H, reported beside the baselines and not merged with them.**
  - On the 581 units: P3 proved for 285 units (223 rules), P3 refuted for 99, and no hardening
    produced for 197.
  - P3 says that every τ⁺ obfuscation of a command the *original* rule detects is detected by
    H. That is not the same property as a ROBUST verdict of a baseline's own language, so the
    rows are not directly comparable.
  - E11 re-checks P3 under scope (ii) (389/389).
- **Predictions.**
  - B1 stays EVADABLE wherever QuoteInsertion, CharacterInsertion or a token-level modifier
    applies: **met**. B1 equals B0 within timeouts (457 EVADABLE in both).
  - B2 removes some evasions but stays EVADABLE for most pairs: **partly met**. B2 is ROBUST on
    96 units against B0's 25. It is decidedly EVADABLE on 190 of 581 (33%), and 201 time out,
    so "most" is not established.
  - B3 is ROBUST for some pairs: **met** (115).
  - The false-positive cost of B3 (measure (c)) is pending: E6-A1 (OpTC) and the SOCBED split.
- **Replication against the local run (A's host; registered as a determinism check).**
  - 850 decided verdicts are the same.
  - 110 differences involve a TIMEOUT or ERROR on one side; in another 110 both sides are
    TIMEOUT or ERROR.
  - **6 decided verdicts differ. This is reported as a finding, as A2 requires.** In all 6 the
    local run returned UNDETERMINED for lack of memory ("state explosion in the whole-language
    image (memory limit)") after 46–77 s. The runner decided EVADABLE after 108–234 s, with a
    replayed witness.
  - Root cause: an UNDETERMINED from the memory limit is a resource outcome, not a decision. The
    local failures came early, while A's host was under memory pressure from other jobs, which
    is consistent with failed allocations rather than the per-worker limit. A2's rule counted
    every UNDETERMINED as decided.
  - There is **no ROBUST-versus-EVADABLE disagreement**, and no disagreement among the
    refinement-exhausted UNDETERMINED verdicts.
  - From now on, the registry treats UNDETERMINED (memory) as resource-limited in every
    replication check.
- **Not yet reported.** Measures (b), (c) and (d).

### E6 amendment A3: execution of measures (b)–(d) (registered 2026-12-08, before the run; the commit time is the registration time)

- **Why.** Measures (b), (c) and (d) were registered with E6 but never run; the manuscript
  marks them pending. They can be run within the remaining compute, so they are run rather than
  reported as not measured.
- **Command.** `exp_baselines.py --mode empirical` (driver unchanged since `6dd67cf`), with
  `--records` the v3 universal records, `--modifiers all`, `--samples 40 --seed 7` (the driver's
  defaults), the ArgFuscator models, `--attacks` and `--evasions` the AMIDES files under
  `experiments/robustness/data/`, `--benign` the public SOCBED process-creation sample
  (`all`, `train`, `validation`) and `--amides-model` the B4 model of E6 and E6-A1
  (`train_rslt_misuse_svc_rules_f1_0.zip`). Python: A's `venv_amides`. One process, `nice 19`,
  virtual memory capped at 4 GiB; it starts when E7 (amendment A2) exits, beside the two E2-R
  processes of R-C-4 A3.
- **Population (counted before the run, without any detector outcome).** 68 v3 (rule, tool)
  pairs have at least one AMIDES Match event that invokes the tool and that the original rule
  matches: 260 (pair, event) units, 262 (pair, event, profile) units. H (P1 and P3 proved)
  exists for 29 of the 68 pairs.
- **Measures, as registered in E6.** (b) per detector (B0–B3, H, B4 at 0.5 and at the
  zero-FP point), detected / replayed variants and the number of pairs with a miss, both over
  the pairs where the detector exists and over the 29 pairs where H exists (same samples for
  every detector); undecided matcher evaluations are counted, not dropped. (c) false positives
  on the SOCBED validation split and on the full public sample (701 events), per rule or per
  (rule, tool) for B3 and H. (d) B4's verdict on the 5 public `Evasion_Cmdline` events.
- **Not measured.** ρ: for a VERIFIED least repair, detection of every τ⁺ variant of a command
  the original rule detects holds by construction (it contains the image), and the driver does
  not evaluate ρ. Its false positives are measured on OpTC in E6-A1.
- **Disclosed before the run.** A one-pair smoke run (`--samples 10`, code `0e71a7f+dirty`,
  2026-12-05) was executed and seen; it is not part of any denominator. Variants are a sample
  (40 forward outputs, at least 10 random closure words, and the decision witness, each
  replayed), so (b) estimates detection over sampled variants, not over the whole image; H's
  P3 and B0–B3's verdicts (measure (a)) are the exhaustive statements.
- **Predictions.** H detects every replayed variant on its 29 pairs (P3). B0 and B1 miss
  variants on most pairs. B2 and B3 detect more than B0. B4 detects many variants.
- **Result (run 2026-12-08 06:12–07:18 UTC, exit 0; started at code `fd2988b`, output records
  `0edae67`, no file under `experiments/` differs between them; aggregates only, records in the
  evidence repository `scratch/e6emp`).**
  - (b) Detected / replayed variants on the 68 pairs (pairs with a miss): B0 8,203 / 12,945
    (51), B1 8,424 (50), B2 10,840 (24), B3 10,503 (25), B4 at 0.5 11,415 (22), B4 at the
    zero-FP threshold 0.407 11,596 (14). H on its 29 pairs: 3,993 / 3,993 (0). On the 29 H pairs
    (3,993 variants): B0 1,489, B1 1,565, B2 3,105, B3 3,027, B4 3,602 and 3,708. Undecided
    matcher evaluations: 0 for every detector.
  - (c) Units with a false positive on the SOCBED validation split / full public sample (701
    events, 102 distinct): B0 2 / 3 of 406 rules, B1 2 / 3 of 406, B2 3 / 4 of 405, B3 2 / 15 of
    767 (rule, tool) pairs, H 0 / 0 of 274 units. B4: 0 false-positive events on validation
    (including the 17 validation forms absent from training) and on the full sample, which
    contains its training data.
  - (d) B4 flags 5 of the 5 public `Evasion_Cmdline` events at both thresholds.
  - Every registered prediction held. Reported in article §8.5 and Supplementary S19.3.

## E7: deployability in a real Sigma back-end engine (registered 2026-12-05 14:10 UTC, before any run)

- **Question.** Do the original rules (B0), the hardened rules (H) and the least repairs (ρ)
  behave in a real Sigma back-end as they do in RuleProof's matcher? Register rows R31, R32.
- **Engine.** pySigma 2.4.0 with pySigma-backend-sqlite 2.3.0, executed in SQLite 3 (Python
  `sqlite3`), with `REGEXP` bound to Python `re`. This is the execution model of the Zircolite
  Sigma tool. The H rules are converted after the portable regex translation (E4). ρ becomes a
  Sigma rule: the original rule OR, per group, (the group's cubes AND
  `CommandLine|re: <regex of L(H_v)>`). The regex comes from state elimination over the
  certificate's class NFA, with each class written as a character set.
- **Events.** AMIDES attack events (`amides_matches.json`, recall) and the distinct OpTC benign
  events of every extracted day (E6-A1). Each event becomes one row of a table whose columns are
  the event's fields.
- **Measures.**
  - Per rule and detector: conversion success, query errors, and agreement between the engine
    and RuleProof's matcher on every event.
  - Every disagreement is classified by cause, e.g. SQLite `LIKE` folding only ASCII, regex
    dialect, or a field-mapping difference.
  - For ρ: regex size (characters) and conversion success.
- **Expected limits (stated before the run).** SQLite `LIKE` is case-insensitive only for
  ASCII, while Sigma requires full case-insensitivity. Disagreements on non-ASCII letters are
  therefore expected and are reported as a back-end limitation, not hidden.
- **Smoke test (2026-12-05 ~14:20 UTC; not part of any denominator).** First 40 v3 records:
  26 B0 and 18 H detectors, all converted. Events: 451 AMIDES attack events, 5 AMIDES
  evasion events and the 33,832 distinct OpTC events of 2019-09-16. Every detector agreed
  with RuleProof's matcher on every event. Matches: 10 attack events for B0 and 10 for H;
  none on the OpTC or evasion events. 210 s.
- **Status.** Run under amendment A2; result below (E7-A2 result).

**E7 amendment A1: ρ to regex, method and caps (registered 2026-12-06, before the batch run).**
- *Converter.* `experiments/infinity/lstar_regex.py`.
  1. It first tries determinisation and minimisation, capped at 20,000 DFA states, because a
     minimal DFA often gives a much shorter regex.
  2. If determinisation passes that cap, it eliminates states on the ε-free class NFA. This is
     the method registered above.
  3. In both cases the next state removed is the one with the smallest (in-degree × out-degree),
     and the regex is capped at 2,000,000 characters.
- *Caps.* A result over a cap is reported as TOO_LARGE, with the stage and the size reached. It
  is never truncated or approximated.
- *Validation.* Sampling: 300 NFA walks, 300 random words and 300 one-character mutations,
  comparing `re.fullmatch` with the saved repair's own simulation. This is evidence, not
  equivalence.
- *Units.* Every saved E2 least repair (one per assignment group) with outcome VERIFIED, at the
  time of the run. The rest of E2 follows after the merge. Each repair gets 300 s.
- *Measures.* For each repair:
  - success, or TOO_LARGE (and at which stage);
  - regex length, and the DFA, minimal-DFA or NFA size;
  - validation mismatches.

  A group whose command-line condition is `true` gives the universal language; these are
  counted separately.
- *Prediction.* Most least repairs are too large to deploy as a single regex. A 2 MB cap is far
  above what real back-ends accept.
- *Pre-registration tests (not in any denominator).*
  - Two such groups gave the universal regex, with 892 sampled words and 0 mismatches.
  - A third group passed 200,000 DFA states, and its NFA elimination passed 2 MB with 314
    states left.
- *Scheduling.* The batch starts after E11 finishes, so that it does not add load to A's E2
  run, whose time-outs depend on the load.

**E7 amendment A2: the full run in parts (registered 2026-12-08, before the full run; time is
the commit's).**
- *Why.* One `exp_deploy.py` process would need about 17 h. That estimate scales the smoke
  test (210 s for 40 records against one OpTC day) to 768 records against 7 days.
- *Change, execution only.* `e7_parts.py` computes the same thing with `exp_deploy.py`'s own
  functions:
  - the same detectors and skip reasons, and the same event sets and SQLite table;
  - per detector, the same conversion, engine query, matcher and classification, and the same
    counters.
  - Detectors are split into 4 parts by SHA-256 of the detector key, with a per-detector
    checkpoint. `aggregate` checks that every detector is present exactly once and sums the
    counters.
- *Check, before the full run.* With `--limit 40` and the 2019-09-16 day, the parted run in 2
  parts reproduced the smoke test's `deploy.json` (`out/e7_smoke2`) exactly: every counter,
  the detector counts, the event counts and the skip reasons.
- *Inputs.*
  - The v3 records (`a2c61b3a…`) and SigmaHQ `9688134`.
  - `amides_matches.json` (attacks) and `amides_evasions.json`.
  - All 7 OpTC benign days, the same as E6-A1.
- *ρ.* Not converted here. E7-A1 found no non-trivial least repair expressible as one regex
  within the caps. The conversion of the other E2 shards' repairs is run separately, if it is
  run.


**E7-A2 result** (parts 2026-12-08 01:28–06:32 UTC, resumed twice from their per-detector
checkpoints after container reclaims at 03:45 and 05:08; aggregate exit 0 at 07:23 UTC. The parts
started at code `ee5de91` and the aggregate records `94c2a68`; `e7_parts.py` and `exp_deploy.py`
are identical in the two. Records and logs in the evidence repository `scratch/e7_full`;
aggregates only).
- *Detectors.* B0 406 and H 274, all converted; none skipped; no conversion or query errors;
  0 undecided matcher evaluations.
- *Events.* 451 AMIDES attack, 5 AMIDES evasion, 516,039 distinct OpTC benign events (7 days,
  every MD5 check passed). Detector–event evaluations: B0 183,106 / 209,511,834 / 2,030; H
  123,574 / 141,394,686 / 1,370 (attack / benign / evasion); 351,216,600 in all.
- *Agreement.* Engine and matcher agree on every event for 274 of 274 H detectors and 405 of
  406 B0 detectors. Matches (engine / matcher): B0 attack 323 / 327, benign 1,953 / 1,953,
  evasion 1 / 2; H attack 91 / 91, benign 6 / 6, evasion 0 / 0.
- *Disagreements.* 5 (4 attack, 1 evasion), all matcher-only, all from the B0 rule
  `proc_creation_win_renamed_binary_highly_relevant`; the registered classifier labels them
  `other`. Diagnosis after the run (not a registered category): pySigma-backend-sqlite compiles
  a value without wildcards or escapes to SQLite `=`, which is case-sensitive, so
  `OriginalFileName='rundll32.exe'` misses the events' `RUNDLL32.EXE`, which Sigma's
  case-insensitive matching (and the matcher) match. A back-end case-folding limitation, as
  expected at registration, but through `=` on ASCII rather than `LIKE` on non-ASCII letters.
- Reported in article §8.5 and Supplementary S18.

**E7-A1 result** (batch 2026-12-06 15:54–17:09 UTC, code `9e783fd45d4e`; records private, SHA-256
prefix `8a2fe4cfcf242d5e`; aggregates only).
- *Units.* The 122 VERIFIED least repairs saved by A's E2 run when the batch started: 122
  assignment groups from 25 (tool, profile) units.
- *Outcomes:*
  - **5 universal**: the group's command-line condition is `true`, so the minimal DFA has 1 state
    and the regex is trivial. Counted separately, as registered. Validation found 0 mismatches
    in 4,481 sampled words.
  - **115 TOO_LARGE.** In every one, determinisation passed the 20,000-state cap. State
    elimination on the ε-free NFA then passed the 2,000,000-character cap, with 314 to 3,609
    states still to eliminate (NFAs of 1,302 to 7,675 useful states).
  - **2 errors**: 1 time-out at 300 s and 1 killed by the memory limit (exit 137). Not counted
    as either outcome.
  - **0 non-universal least repairs** were converted to a single regex within the caps.
- *Prediction met*, more strongly than stated. No non-trivial least repair in this set is
  deployable as one regular expression under the caps. ρ is deployable only as an automaton
  matcher (`least_match.py`, which decides membership in L(H) directly), or after a
  non-optimal size-bounded approximation, which loses the least-repair guarantee.
- *Scope.* These are the repairs of positions 0–121 of A's E2 shard, in the plan's
  small-first order. Larger instances are not expected to convert more easily, but that
  is not measured. The remaining E2 repairs are converted after the merge.

## E8: independent binding check (L21; registered 2026-12-05 14:10 UTC, before any run)

- **Question.** Is each certified automaton the language of the rule it names (rule binding)?
  Does each certified chain contain the image computed by an independent ArgFuscator model
  (model binding)? Register row R27.
- **Method.**
  - `export_certs.py` regenerates and keeps every E1 certificate. A regenerated SHA-256 equal to
    the recorded one shows deterministic production.
  - A clean-room binder (`independent/binder/`), written without reading RuleProof's producer
    code, compiles each rule from its YAML. It decides L_binder = L(A_cert) at the character
    level, for every exported group.
  - Model binding is a second stage, registered separately before it is run.
- **Outcomes.** BOUND, MISMATCH (with a witness, investigated against the Sigma specification),
  UNSUPPORTED (the construct is named) and ERROR. All counts are reported.
- **Rule binder built (2026-12-05 ~17:20 UTC)** in `independent/binder/`.
  - **Independence.** Its own interval automata and a Sigma compiler written from the
    specification documents. No RuleProof producer code was read or imported. 23 unit tests.
  - **Each certificate is checked for:**
    - L_v = L(A_cert), at character level;
    - cube consistency within the group;
    - irrelevance of the atoms the cube leaves out.
  - **Shown to detect errors.** Deliberate mutations of rules, cubes and certificates were each
    caught with a shortest witness.
  - **Rule coverage.** 1,187 of 1,193 process_creation rules compile. The rest: `\b` in 2 rules,
    a bound above 200 in 1, resource limits in 3.
- **Trial results (not the denominator).** 5 of 5 PCC 2 and 5 of 5 PCC 1 certificates are BOUND
  (lead re-run: 5 of 5). These five languages are simple (mostly Σ*), so the full export is the
  real test.
- **Result, rule binding (completed 2026-12-06 11:24 UTC).**
  - Scope (i), PCC 2: the 278 VERIFIED groups of E1c were regenerated (`export_certs.py --chars`).
    All 278 are byte-identical to E1c's recorded certificates (SHA-256), so production is
    deterministic at character level. The binder found **278 of 278 BOUND**.
  - Scope (ii), PCC 1: 238 of 238 BOUND (E1-ii).
  - Every certified group in both scopes is therefore bound to its rule. No certificate failed
    to bind, and no rule failed to compile among the certified ones.
- **Status.**
  - Rule binding: complete.
  - Model binding (stage 2: τ's image rebuilt independently of RuleProof's model code) is not
    built. L21 stays partly open on the model side, and the paper says so.

## E9: Windows semantic validation (approval B, registered 2026-12-05 14:10 UTC)

- **Question.** Do variants of harmless commands produced by ArgFuscator's own generator, and the
  multi-character case mappings of L25, behave like the original commands on real Windows?
- **Package.** `experiments/infinity/windows_validation/`: harmless invocations, generator
  variants (seeded), argv-echo fixture, case-mapping tests, runner, analysis with Clopper–Pearson
  intervals.
- **Where.** This container cannot run Windows (no KVM). The package runs in an isolated
  Windows VM or Windows Sandbox, chosen by the author, or in a GitHub Actions Windows runner
  once the author approves.
- **Package built (2026-12-05 ~17:00 UTC).**
  - 41 of 44 tools covered. regsvr32, wscript and msiexec have no harmless console mode; cscript
    covers the script host.
  - 4,320 generator variants: ArgFuscator's real modifier code, run headless with a seeded PRNG
    on the harmless commands only. Reruns give identical output.
  - Case-mapping tests for L25, using the 102 BMP characters whose JS `toUpperCase` is
    multi-character. 76 of them occur in RandomCase's flip relation, the L25 figure; RuleProof's
    table `js_case_tables.json` gives the same counts.
  - An argv-echo fixture and a reference splitter, which matches Microsoft's documented
    CommandLineToArgvW examples.
  - A PowerShell 5.1 runner and an analysis with Clopper–Pearson intervals.
- **Tested here:** the Node harness, the analysis (on a synthetic CSV) and the reference
  splitter. **Untested** (no Windows or pwsh here): the PowerShell scripts and the C fixture.
- **Predicted non-equivalence, stated before any Windows run.** Several profiles apply
  RandomCase to `value` and `path` tokens. For case-sensitive consumers, e.g. `findstr /L`
  search strings, such variants should change behaviour.
- **Status.** Waiting for the author to choose where it runs (Windows Evaluation VM, Windows
  Sandbox, or the inactive GitHub Actions workflow, which needs approval). No Windows result
  exists yet.

**E9 amendment A1: where and how it runs (registered 2026-12-06, before any Windows run; author decision D1).**
- *Where.* A GitHub-hosted `windows-latest` runner on the public repository
  (`.github/workflows/windows-validation.yml`). The workflow is triggered only by a change to
  `experiments/infinity/windows_validation/RUN_REQUEST` on the integration branch. Results go
  to the branch `results/winval`.
- *Isolation.* A hosted runner is not an isolated VM. Only `harmless_commands.json`
  invocations are run, as the package's safety design requires.
- *Coverage, nothing sampled.*
  - (a) All 4,320 committed variants (`-MaxPerScenario 0`), 15 s per process, including the
    two tools flagged admin-required (read-only `bcdedit`/`fltmc` enumerations; the runner is
    an administrator). Admin-only tools are not skipped.
  - (b) The L25 case-mapping tests.
  - (c) The 11 documented argv cases.
  - (c+) *Added measure.* Every variant and every original, with the program name replaced by
    `argv_echo.exe`, is passed verbatim to CreateProcessW. Each line records whether
    CommandLineToArgvW, the CRT and the reference splitter agree on argv[1:].
- *Determinism check, also added.* The workflow clones ArgFuscator.net at `aeca415`, rebuilds
  the bundle with TypeScript 6.0.2 and regenerates the variants. It then records whether
  their SHA-256 equals the committed `variants.jsonl`.
- *Analysis.* As registered: `analyze.py`, with Clopper–Pearson intervals per tool and
  modifier.
  - Every non-equivalence is reported with its category; none is excluded.
  - A failed step is reported as failed: steps continue on error, and the step outcomes are
    saved with the results.
- *Predictions (unchanged).*
  - RandomCase on `value`/`path` tokens changes behaviour for case-sensitive consumers.
  - For (c+), the reference splitter, CommandLineToArgvW and the CRT agree on almost all
    lines. Any disagreement is reported individually.
- *Limits stated in advance.*
  - One Windows image (the runner's Windows Server version), not Windows 10/11 client builds.
  - This validates the generator variants of harmless instantiations. It does not cover the
    whole support of τ_p, nor attack commands.

**E9 amendment A2: added measure (b2) (registered 2026-12-06 15:22 UTC, while run 1 was in
progress and before any of its results were seen; it applies from run 2).**
- *Question.* Does a real Windows program read a JavaScript multi-character case mapping as the
  ASCII letters? This is the L25 question asked of a program's argument parser rather than of a
  string-comparison API.
- *Method.* `case_mapping/ligature_argv_test.ps1` runs `net.exe stop` and `net.exe start` on a
  fixed service name that cannot exist (checked before the run). The sub-command is written
  in ASCII, in upper case, and with U+FB05 or U+FB06 in place of `st`. A nonsense sub-command is
  the control. Each case is classified from net.exe's output: `SUBCOMMAND_UNDERSTOOD` (message
  2185, "service name is invalid"), `SYNTAX_ERROR`, or `OTHER`. All raw exit codes and output
  heads are kept. It is harmless: no service exists to stop or start.
- *Prediction.* The ASCII and upper-case forms are understood. The ligature forms give
  `SYNTAX_ERROR`, because Windows case mapping is one-to-one per UTF-16 unit. If so, witnesses
  that need a multi-character flip are generator artefacts for this program (L25).

**E9 run 1: result** (GitHub Actions run 47665991878, commit `d576ef4`, Windows Server 2025
Datacenter build 26100, runner image win25-vs2026 20261129.326.1, 2026-12-06 15:17–15:23 UTC;
raw outputs on branch `results/winval`, `winval/run-47665991878-1/`).
- *Determinism.* The variants regenerated from ArgFuscator `aeca415` are byte-identical to the
  committed file (SHA-256 `8564f35d…`, LF line endings). The workflow's own check reported
  `identical: false`. It had hashed the Windows checkout, which `core.autocrlf` converts to CRLF
  (`3aa2c5b3…`, which is exactly the committed file with CRLF). This reconciliation was done
  after the run and can be checked by anyone. Run 2 compares the LF forms and saves the
  regenerated file.
- *(a) Generator variants.*
  - 4,320 registered; 4,220 run. The 100 `wmic` variants were not run because `wmic.exe` is
    absent from Windows Server 2025 (recorded as `exe_not_found`, not counted as equivalent).
  - Of the 4,220: 3,990 equivalent (94.5%) and 230 not equivalent. By category: 216
    output_differs, 10 both_differ, 4 variant_timeout.
  - They concentrate in a few (tool, scenario) cells:
    - taskkill: RandomCase 20/20, all 20/20;
    - icacls: RandomCase 20/20, all 20/20, FilePathTransformer 16/20;
    - extrac32: RandomCase 20/20, all 20/20 (15 output, 3 timeout, 2 both), QuoteInsertion 4/20
      both;
    - certutil: FilePathTransformer 17/20, all 17/20;
    - expand: FilePathTransformer 17/20, all 14/20, Sed 3/20;
    - xcopy: all 10/20, FilePathTransformer 7/20;
    - reg: CharacterInsertion 2/20, all 2/20 (both);
    - certreq: all 1/20 (timeout).
  - Every other cell is 20/20 equivalent. Per-cell Clopper–Pearson intervals are in
    `analysis.json`.
  - *Cause not yet determined.* Run 1 kept only hashes of the normalised output. In many
    output_differs cells the exit codes are equal (e.g. taskkill 128 and 128), which fits output
    that echoes the case-changed argument, but that is not established. **No variant is
    reclassified.** Run 2 adds diagnostics without changing any classification.
- *(b) Case mapping (L25).* 40 of 40 characters behave as predicted. The JavaScript
  multi-character upper-case form is not equal under .NET OrdinalIgnoreCase, not `CSTR_EQUAL`
  under `CompareStringOrdinal(ignoreCase)`, and not found by a file-system lookup. Each
  character's own .NET upper-case form passes all three checks (40 of 40). U+FB05 and U+FB06
  were not among the 40 characters; (b2) covers them.
- *(c) argv.*
  - Documented cases: the CRT matches the expected argv in 11 of 11 cases,
    CommandLineToArgvW in 10 of 11. For `"a""b" c`, CommandLineToArgvW gives `a"b c`: it stays
    in quote mode after a doubled quote. The CRT gives `a"b` and `c`. This is a known
    difference between shell32 and the post-2008 CRT; the expected file followed the CRT.
  - (c+): 4,361 lines (41 originals and 4,320 variants). CommandLineToArgvW, the CRT and the
    reference splitter agree on argv[1:] for every line; 0 errors.

**E9 amendment A3: diagnostics for run 2 (registered 2026-12-06, after run 1's results were
seen; disclosed as such).** These measures only describe; no classification rule changes, and
run 1's numbers stand as the registered result.
- `run_validation.ps1` runs each original twice and records `baseline_stable`.
- For non-equivalent variants only, it records `out_eq_ignorecase` and the first 240
  characters of both normalised outputs.
- The regeneration check compares LF forms and saves the regenerated variants.
- Every step has an id, so `step_outcomes.json` records each step's outcome.
- Any explanation of the 230 non-equivalences drawn from these diagnostics is reported as a
  post-hoc analysis, next to the registered counts.

**E9 run 2: result** (run 47666915428, commit `302690c`, the same image;
`winval/run-47666915428-1/`).
- *Reproduction.* All registered counts are identical to run 1: 4,220 run, 3,990 equivalent,
  216 output_differs, 10 both_differ, 4 variant_timeout, wmic absent. Every step succeeded.
  The regenerated variants equal the committed file (LF SHA-256 `8564f35d…`, `identical: true`).
  Every original's output was stable across two runs (4,220 of 4,220 `baseline_stable`).
- *(b2) Ligature argv test: prediction confirmed.*
  - `net stop` and `net start` in ASCII or upper case are understood: message 2185, exit 2.
  - With U+FB05 or U+FB06 in place of `st`, net.exe gives a syntax error (exit 1).
  - The nonsense control also gives a syntax error.
  - So for this program a JavaScript multi-character case mapping does not stand for the ASCII
    letters. Witnesses that need such a flip are generator artefacts (L25). This includes the
    finding of the 2026-12-05 disclosure assessment.
- *Post-hoc classification of the 230 non-equivalences* (amendment A3;
  `posthoc/classify_nonequiv.py`, written after both runs were seen). It is judged on the
  first 240 characters of output, so it is approximate:
  - 99 ECHO_CASE: the outputs differ only in letter case; the program echoes the
    case-changed argument (taskkill, icacls, extrac32);
  - 101 ECHO_PATH: equal once the echoed fixture path and column padding are normalised
    (certutil, expand, xcopy, icacls);
  - 30 BEHAVIOUR:
    - reg 4: CharacterInsertion inside the `query` sub-command is rejected;
    - extrac32 9: QuoteInsertion makes `/"d"`, rejected as an invalid switch, and 3 timeouts;
    - expand 4: a Sed rewrite turns listing into extraction;
    - certreq 1 timeout;
    - icacls 12, where the 240-character prefix may have cut an echo.
  - Bounds: strict equivalence is 3,990 of 4,220 (94.5%). Counting echo-only differences as
    equivalent gives at most 4,190 of 4,220 (99.3%). At least 18 variants (reg, extrac32,
    expand) are behaviourally different. ArgFuscator's execution-equivalence claim (L05) fails
    for these (tool, modifier) cells.

## E10: first-token sensitivity of ROBUST verdicts (finding R6-1; registered 2026-12-05 22:24 UTC (commit 512cec6), before the full run)

- **Trigger.** The v3 cross-check (independent, sampled) found 1,987 contradictions of ROBUST
  verdicts. All were confirmed by the independent generator replay, and all fall in 4
  (rule, tool) units, 3 of them on the trimmed domain whose verdicts E1 certified. Every one is
  on a command line whose first token is not the tool's basename.
- **Root cause.** `argfuscator_global.type_ok(profile, tool)` restricts τ⁺_p to command lines
  whose first token invokes the tool by name. ArgFuscator has no such restriction. So
  τ_p ⊆ τ⁺_p fails outside that set, and was undocumented (new limitation L28).
- **Question.** How many v3 ROBUST verdicts depend on the restriction?
- **Method.** Re-decide every ROBUST (rule, tool, profile, domain) unit with the first token
  unrestricted (`tool=None`), same code and the same 240 s budget. Outcomes: STILL_ROBUST,
  FLIPPED_EVADABLE, UNDETERMINED, TIMEOUT, ERROR.
- **Consequence, whatever the result.**
  - Robustness is reported under both attacker scopes: (i) the invoked binary keeps its name;
    (ii) arbitrary first token, which covers renamed binaries.
  - E1 certificates remain valid statements about scope (i). They are re-certified for
    scope (ii) where it holds.
- **Smoke test (not part of the denominator).** First 4 units: 2 STILL_ROBUST, 2 FLIPPED_EVADABLE.
- **Result (completed 2026-12-05, code 512cec6df675, 511 units; aggregates only).**

  | Domain | ROBUST units under scope (i) | STILL_ROBUST under (ii) | FLIPPED_EVADABLE | UNDETERMINED | Flip rate, 95% CP |
  |---|---|---|---|---|---|
  | trimmed (E1-certified) | 257 | 237 | 19 | 1 | 7.4% [4.5, 11.3] |
  | all | 254 | 233 | 20 | 1 | 7.9% [4.9, 11.9] |

  *Note (2026-12-06, challenge CH-B-6).* The intervals in this table treat the 257 units as
  independent trials. They are a census of all ROBUST units and cluster by rule (the 19 flips
  come from 4 of 62 rules), so the publication reports the counts with the rule-level count
  (4 of 62) beside them. An interval, if kept, is computed at rule level (Clopper–Pearson 95%
  [1.8, 15.7]%) with the population assumption stated. The numbers above are unchanged.

  - The flips come from 4 of the 62 rules that have a ROBUST unit. They are child-process and
    parent-image rules whose atoms do not constrain the child's command-line head.
  - By tool: regsvr32 8, cscript 6, wscript 6, powershell 5, bitsadmin 4, wmic 2, netstat 2,
    nltest 2, tasklist 2, ping 1, certutil 1.
  - Both UNDETERMINED units are the renamed-schtasks rule (p0, both domains). The
    whole-language image hit the memory limit (133 s and 141 s). The procedure stays sound: it
    does not return ROBUST.
  - All 4 cross-check contradiction units now get a non-ROBUST verdict (3 EVADABLE,
    1 UNDETERMINED). No ROBUST verdict under scope (ii) is contradicted by the cross-check
    sample.
  - Time per unit: median 0.01 s, max 141 s.
- **Consequences.**
  - 237 of the 257 E1 certificates (92.2%) have verdicts that also hold under scope (ii). They
    must still be re-certified with a tool-free model before they are called certified for (ii).
  - 20 certificates are valid only for scope (i): the 19 flips, plus the renamed-schtasks
    unit, which is vacuous under (i) because that rule targets renamed binaries.
- **Status.** Complete. Scope (ii) is the paper's primary attacker scope. Next: re-certify
  scope (ii) (E1-ii).

## E10-X: cross-check of scope-(ii) ROBUST verdicts (registered before the fresh-seed run)

- **(a) Re-reading the existing v3 cross-check (no new samples).** Its records were restricted
  to the 470 units (237 trimmed, 233 all) that E10 found STILL_ROBUST:
  - 441 units checked, 29 check timeouts (300 s);
  - 715,350 matched commands and 7,785,365 forward generator outputs;
  - **0 contradictions**.

  All 1,987 earlier contradictions lie in the 5 units E10 made non-ROBUST: 1,978 in renamed
  schtasks (UNDETERMINED, both domains) and 9 in 3 FLIPPED units.
- **(b) Fresh-seed run.** `experiments/infinity/crosscheck_scope2.py` runs the unchanged
  cross-check on the same 470 units, with every seed salted (`s2`), so every sample is new.
  - Prediction: 0 contradictions.
  - Any contradiction is a soundness defect of the scope-(ii) verdicts and is reported.
  - Queued after audit A1, `--jobs 2`.
  - **Result (completed 2026-12-06 ~11:50 UTC).**
    - Of the 470 units (225 rule-tool pairs), 423 were checked and 47 hit the 300 s check
      timeout.
    - 397,758 matched commands, each also decided ROBUST by the exact per-command procedure.
    - 4,480,412 forward generator outputs.
    - 12,666 sampled commands fell outside the model's domain and were skipped.
    - **0 contradictions.**
  - Together with (a): over 1.1 M sampled commands and 12.3 M generator outputs from two
    independent seed sets, no scope-(ii) ROBUST verdict is contradicted. This is evidence, not
    proof: the cross-check samples.

## E11: hardening P1/P3 under attacker scope (ii) (registered before the full run)

- **Question.** OMEGA proved P3 for its hardened rules under scope (i): every generator output
  of an event the original rule matches is matched by the hardened rule, provided the first
  token is the tool's basename. Which of those proofs still hold when the first token is
  arbitrary?
- **Method.** `experiments/infinity/exp_harden_scope2.py` re-runs `obf_repair.harden`
  unchanged, with `GlobalModel.of(profile, None)`. Units: every v3 record whose hardening ran
  without a time-out or error (389 records). Time limit: the pipeline's,
  2 × 240 s × profiles. Patch check: under the patch, `GlobalModel.of(p, "tasklist")` has a
  7-state TypeOK automaton, the same as scope (ii); scope (i) has 48.
- **Measures.**
  - Emitted YAML identical to v3 (synthesis must not depend on the scope).
  - P1.
  - P3 under scope (ii) against v3's P3: True→True, True→False (counterexample kind
    filter-entry or residual), True→None, and the other cells.
- **Prediction.**
  - YAML identical everywhere.
  - Most P3=True proofs hold: the widened patterns tolerate the modifiers wherever they occur.
  - P3 fails where an exclusion (filter) depends on the first token.
- **Consequence.** Repair claims and any SigmaHQ contribution (approval A) use the scope-(ii)
  P3.
- **Smoke test (not in the denominator).** The first 3 records: YAML identical, P3 True→True.
- **Result** (complete 2026-12-06; 389 of 389 records; code `89cc68e3bd70`; records SHA-256
  `6d3e9018…94df5b0`, scratch, mirrored to the private repository).
  - *Emitted YAML.* 379 of 379 emitted records are identical to v3. The other 10:
    - 8 were not emitted, in v3 either, for the same reasons: 6 "multi-character case flip
      not supported in a class", 1 Sed window limit, 1 regex anchor;
    - 2 timed out (ping, regedit), both P3 None in v3.
  - *P1.* 379 True→True; 10 None (the 8 not emitted and the 2 timeouts).
  - *P3* (v3 → scope (ii)):

    | v3 \ scope (ii) | True | False | None |
    |---|---|---|---|
    | True | **274** (223 rules) | 0 | 0 |
    | False | 0 | 99 (89 filter-entry, 10 residual) | 0 |
    | None | 1 (curl, 621 s) | 0 | 15 (incl. 2 timeouts, 8 not emitted) |

  - *Predictions.*
    - YAML identical everywhere: confirmed.
    - Most P3 proofs hold: all 274 hold.
    - P3 fails where a filter depends on the first token: not observed, 0 of 274.
  - Time: median 13.8 s, max 620.7 s per record.
  - *Scope of the result.* Every P3 here is relative to τ⁺_p. Whether τ⁺_p contains the real
    generator is tested by E12. P3 inherits any miss E12 confirms.

## Smoke tests already run (not part of the denominators)

| Rule / tool | Classes | Chain | Certificate | Check |
|---|---|---|---|---|
| `proc_creation_win_arcsoc_susp_child_process.yml` / wmic | 214 | 0.3 s | 813 KB | VERIFIED robust, 4.7 s |
| same rule / powershell | — | 37 s | 13.5 MB, 34,735 invariant entries | VERIFIED robust, 34 s |

The first two least-mode smoke tasks (addinutil and powershell rules) timed out at 400 s.

## E1-ii: certificates under attacker scope (ii), arbitrary first token (registered before the full run)

- **Question.** Which of the 257 trimmed-domain units that E1 certified under scope (i) can be
  certified when the first token is unrestricted?
- **Method.** `experiments/infinity/exp_certify_scope2.py` runs `exp_certify.py --mode robust`
  with `GlobalModel.of(profile, None)`. Everything else is identical to E1: the same producer,
  the Coq-extracted checker, a 900 s timeout and the same unit order. The 19 E10 flips are
  included as a control.
- **Prediction.**
  - About 237 CERTIFIED (the E10 STILL_ROBUST units), minus timeouts, which may increase
    because the first-token stage is larger.
  - The 19 flips end as EVADABLE_CONFIRMED: a counterexample from the class-level chain,
    confirmed by the exact recheck.
  - Any other outcome on a STILL_ROBUST unit (a confirmed counterexample) would mean E10 and
    E1-ii disagree, and is reported as such.
- **Smoke tests (not in the denominator).**
  - The 6 smallest units: all CERTIFIED.
  - Control (tasklist p0, an E10 flip): EVADABLE_CONFIRMED in 2.6 s.
  - The tool-free TypeOK automaton has 7 states, against 48 under scope (i).
- **Later.** PCC 2 (`--chars`) for scope (ii), then export and the binder.
- **Result (completed 2026-12-06 ~04:05 UTC, code 2f32d6ae8f95, 257 units).**

  | E1-ii verdict | E10 STILL_ROBUST | E10 FLIPPED_EVADABLE | E10 UNDETERMINED |
  |---|---|---|---|
  | CERTIFIED | 237 | 0 | 0 |
  | EVADABLE_CONFIRMED (exact counterexample) | 0 | 18 | 0 |
  | timeout (900 s) | 0 | 1 (powershell p0) | 1 (renamed schtasks p0) |

  - E1-ii and E10 agree on every unit that both decided. They are two code paths: OMEGA's
    universal decision, and the certificate producer with the Coq-extracted checker.
  - Certified: 237 of 237 E10-STILL_ROBUST units, 95% CP [98.5, 100]%. As a share of all 257
    scope-(i) ROBUST units: 92.2%, CP [88.2, 95.2]%.
  - The certified units have 238 groups, all VERIFIED robust (PCC 1).
  - Pair wall-clock: median 37 s, max 791 s.
  - Certificates: median 2.7 MB, max 52.0 MB.
  - Checking: median 26.1 s, max 296 s.
  - The prediction holds.
- **Export and binding (completed 2026-12-06 ~07:55 UTC).**
  - The 238 VERIFIED groups were regenerated by `export_certs_scope2.py`. All 238 came out
    byte-identical to the recorded certificates (same SHA-256) and were VERIFIED again.
  - The clean-room binder (`independent/binder`) found all 238 BOUND. Each certificate's
    language equals the rule's own L_v, rebuilt from the YAML at character level, together with
    the assignment cubes.
  - Model binding (τ's image rebuilt independently) is still not covered (L21, part 2).
- **PCC 2 under scope (ii) (completed 2026-12-06 ~09:50 UTC, code 52fc7791ba68, 257 units).**
  - 237 CERTIFIED, all 238 groups VERIFIED robust_c by the extracted checker. They are exactly
    the E10-STILL_ROBUST units and exactly the PCC 1 CERTIFIED units.
  - **19 of 19** E10 flips EVADABLE_CONFIRMED. The powershell unit that timed out at PCC 1 was
    confirmed here.
  - 1 MemoryError: renamed schtasks, which was UNDETERMINED in E10 and timed out at PCC 1.
  - No disagreement with E10 or with PCC 1.
  - Pair wall-clock: median 13 s, max 265 s.
  - Certificates: median 2.7 MB, max 52.0 MB.
  - Checking: median 9.4 s, max 106 s. This is faster than E1c's 29.6 s under scope (i), which
    ran with more concurrent jobs. Timings are wall-clock on a shared 4-core machine, so the two
    are not a controlled comparison.
- **Status.** Complete: PCC 1, PCC 2, export and rule binding for scope (ii).


## E12: conformance of the real generator to the model (T25; registered 2026-12-06 15:35 UTC, before the full run)

- **Trigger.** internal expert review 1, W5 (`coordination/reviews/EXPERT_REVIEW_1.md`). T25
  (τ_p ⊆ τ⁺_p) had been tested only against artefacts written in this project. The real
  generator was never run as the oracle.
- **Question.** For outputs x of ArgFuscator's own code at `aeca415` from an input c under
  the windows profile p, how often is x outside:
  - (1) τ⁺_p(c) under scope (ii), the model behind every ROBUST verdict and certificate;
  - (2) the same under scope (i);
  - (3) τ_p(c) per the per-command model (`ToolProfile.generates`), which confirms EVADABLE
    witnesses?
- **Generator.** `experiments/infinity/t25_conformance/t25_gen.js`. It runs ArgFuscator's
  TypeScript, compiled by E9's `build_bundle.sh`, in a Node sandbox. The input is tokenised by
  ArgFuscator's own `Modifier.CommandTokenise` with the profile's argument vocabulary, as the
  web UI does. Each modifier is constructed with the model's settings, in model order (scenario
  `all`) and alone (one scenario per modifier). Math.random is seeded per output. Deviation
  from the UI: no retry until the output differs. The retry only removes outputs, so this
  cannot hide a miss.
- **Inputs** (`make_inputs.py`, seed 12; nothing is executed):
  - (H) the 41 harmless commands of E9, 500 seeds per scenario;
  - (S) for each of the 68 models with a windows profile, 250 synthetic commands, 10 seeds per
    scenario. A synthetic command is a tool name in 5 spellings followed by 1–6 tokens, drawn
    from the profile's argument vocabulary or from benign value fragments: reserved domains
    and addresses (RFC 2606/5737), a temp path, numbers, quoting, carets, percent signs, and
    characters with special case mappings.
  - About 1.0 × 10⁶ outputs in all.
  - *Deviation from the review's request, and why.* The review also asked for AMIDES attack
    command lines and members of L_v. Both are attack-shaped; the project rule is never to run
    the generator on attack commands. That gap is stated as a limitation of E12.
- **Check.** `check_membership.py`. τ⁺_p(c) is built once per (profile, c) for each scope;
  every output of c is tested against it, and `generates` is called per output.
  - Each original is classified by `check_domain` as in or out of the domain on which
    verdicts are stated.
  - Outputs of scenarios that use a modifier the profile does not model are counted apart.
  - Budget: 600 s per original. An exceeded budget is counted as "not checked", never as a
    pass.
- **Compute.** GitHub-hosted `ubuntu-latest` runners on the public repository
  (`.github/workflows/t25-conformance.yml`): 20 jobs × 4 processes, at no cost. Results go
  to branch `results/t25`.
- **Primary measure.** In-domain originals, modelled modifiers: the number of outputs with
  (1) false, with a Clopper–Pearson interval over outputs *and* the number of distinct inputs
  and (tool, scenario) cells affected (outputs of one input are correlated). Every miss is
  root-caused to a modifier stage, using the per-modifier traces the generator records.
- **Smoke results seen before this registration (disclosed).**
  - 3 harmless commands × 14 outputs: 2 misses, both powershell `all`. In the trace,
    OptionCharSubstitution writes U+2014 onto an option that Shorthands had just shortened.
    The model admits only `/` and `-` there.
  - 20 synthetic inputs, 1,120 outputs: 83 outputs outside τ⁺_p under both scopes, from 10
    inputs.
    - Some are on in-domain ASCII inputs (net: an abbreviated `/CLOSE` → `/Cl` combined
      with QuoteInsertion; reg CharacterInsertion; tasklist; takeown; nslookup).
    - Some involve Sed on characters with special case mappings (cmstp: U+FB06 rewritten to
      U+02E2).
- **Prediction (stated now).** Misses are concentrated in a few modifier interactions
  (Shorthands or ReorderArgs followed by a character-level modifier) and in Sed's
  case-insensitive matching of special characters, not spread evenly.
- **Consequences, decided now.** Any confirmed in-domain miss of τ⁺_p falsifies T25 as
  stated. Every ROBUST verdict and certificate then remains a true statement about τ⁺_p, but
  not about the generator. The model is corrected as a new version (OMEGA's frozen code is
  not edited in place; the fix is registered as an amendment). The affected units are
  re-decided on the corrected model, and E12 is re-run on it. Until then, the manuscript
  states T25 as falsified, with the measured rate.

**E12 amendment A1** (registered 2026-12-06, before any result of run 1 was seen; run 1 was
already queued).
- *Defect in the driver.* Run 1's driver applied the modifiers of scenario `all` in the model
  file's order. The web UI applies the checked options in document order. That order is the
  registration order of the modifier classes, alphabetical in the bundle, and it is the order
  RuleProof's model assumes (`CANONICAL_ORDER`; loading a profile does not reorder the
  options). Re-running the smoke inputs with the UI's order removed both harmless misses. Both
  had been in the powershell `all` scenario.
- *New scope fact, to be disclosed.* The UI makes the options draggable (`slist`), so a user
  can apply the modifiers in any order. τ_p as RuleProof defines it is the default-order
  generator. A user who reorders the modifiers is outside the attacker model (new limitation
  L30).
- *Change.*
  - `all` now follows the UI's default order.
  - A new scenario, `all_model_order` (the model file's order, which a user can reach by
    dragging), measures order sensitivity and is reported apart from the primary measure.
  - Single-modifier scenarios are unchanged.
- *Run 2 is the primary run.* Run 1 is kept and reported as superseded. Its single-modifier
  scenarios are order-independent and must agree with run 2's.
- *Smoke results with the corrected driver (disclosed).* 20 synthetic inputs, 1,320 outputs.
  The in-domain misses under the UI's order fall in two narrow classes:
  - (a) Sed on characters with special case mappings (cmstp: U+FB06 rewritten to U+02E2);
  - (b) CharacterInsertion after a token that ends in a value character (`key:` gets a
    character appended after the `:`, so the UI's renderer then inserts a separating space;
    reg).
  The other in-domain misses are in `all_model_order`.

**E12 amendment A2: model v4 and run 3** (registered 2026-12-06, before any full-run result of
E12 was seen).
- *Model v4* (`experiments/infinity/model_v4/model_v4.py`). The frozen v3 modules are wrapped,
  not edited. v4 is designed from the smoke misses, so its E12 check is secondary evidence; the
  registered primary measure stays the v3 one.
  - *Renderer spacing.* A respacing stage before the erasing stage of τ⁺ sets each separator
    from the token's final last character. The per-command closure is assembled the same way.
  - *Domain D4.* D minus every command containing one of the 102 characters whose JavaScript
    upper case is longer than one code unit (`argfuscator.expanding()`). This removes Sed's
    misaligned case-insensitive index and RandomCase's multi-character flips, which Windows
    does not treat as case variants (E9 run 2).
- *Smoke check of v4.* All in-domain misses under the UI's order vanish: harmless 0 of 46,
  synthetic 0 of 440. The remaining in-domain misses are all in `all_model_order` (L30).
- *Run 3.* The same generator and the same inputs H and S, plus a new set S4 (seed 13, 250
  commands per model). S4's value fragments contain no D4-excluded character, so D4 is
  sampled densely. Every output is checked against both v3 and v4
  (`model_v4/check_v4.py`).
- *v4 measure.* In-D4 outputs of scenario `all` and of single modifiers: the count outside
  τ⁺(v4) under scope (ii), with distinct inputs and cells, and every miss root-caused. If it is
  0 in about 10⁶ outputs, T25 is supported for v4 on D4, with the order scope of L30. That is
  sampling evidence, not proof.
- *Consequence if v4 passes.*
  - All verdicts are re-decided under v4 on D4. ROBUST verdicts can change only through
    respacing, since D4 is a subset of D.
  - EVADABLE witnesses that use an excluded character, or that rely on the old spacing, are
    re-checked.
  - The re-decision is registered separately before it runs.
- *Run 3 is triggered* once run 2 is running: a new pending run in the same concurrency group
  would cancel a pending one.

**E12 run 1: result (secondary; driver defect of amendment A1)** (Actions run 47667834990, commit
`ef02142`, 20 of 20 jobs succeeded; raw outputs on `results/t25`,
`t25/run-47667834990-1/`; aggregated by `t25_conformance/aggregate.py`).
- Run 1's scenario `all` used the model file's order, so it is the out-of-scope `all_model_order`
  of later runs (L30). Its single-modifier scenarios use the same driver as run 2 and are valid.
- *Harmless (H).* 108,000 outputs; 0 generator errors; 0 tokenisation failures; 0 unchecked.
  - Single modifiers: 87,500 of 87,500 inside τ⁺ (scope (ii)).
  - `all` in model order: 1,775 of 20,500 outside τ⁺, from 8 inputs. This is out of scope (L30).
- *Synthetic (S).* 897,500 outputs; 0 generator errors; 0 unchecked.
  - Single modifiers: 717,859 inside and 9,641 outside, both domains. The per-scenario counters
    do not split by domain.
  - In-domain totals over all scenarios: 843,928 inside, 31,102 outside.
- *Causes, from the recorded misses.* Each file records only its first 300 misses, and all 80 S
  files hit that cap, so this is a prefix sample, not a census.
  - In-domain single-modifier misses: 4,432 have a D4-excluded (expanding) character in the
    input (600 inputs, 13 cells). The other 584 (111 inputs, 7 cells) are all the renderer
    spacing defect, inspected by hand: CharacterInsertion after a value character (`:` or
    `=`) in reg, ipconfig, certutil and certreq, and Sed replacing `:` with a non-value
    homoglyph in makecab, nltest and route. In both cases the UI inserts a separator that
    model v3 omits.
  - No third cause appears in the sample.
- *Reading.* The two v3 defects of amendment A2 recur at scale, and no other cause was seen.
  Run 2 (primary, UI order) and run 3 (v4) follow.

**E12 run 2: result (primary)** (Actions run 47668395644, commit `ba11f47`, 20 of 20 jobs
succeeded; `t25/run-47668395644-1/`).
- *Harmless (H).* 128,500 outputs; 0 generator errors, tokenisation failures or unchecked
  outputs.
  - **Scenario `all` (UI order): 20,500 of 20,500 inside τ⁺ (scope (ii)). Single modifiers:
    87,500 of 87,500.**
  - `all_model_order` (out of scope, L30): 1,771 of 20,500 outside, from 8 inputs.
- *Synthetic (S).* 1,067,500 outputs; 0 generator errors or unchecked outputs.
  - `all`: 162,738 inside, 7,262 outside. Single modifiers: 717,859 inside, 9,641 outside. Both
    domains are counted together.
  - The run's per-scenario counters do not split by domain (see amendment A3). Over all
    scenarios, 6,946 misses are out of domain. The registered primary count, in-domain misses
    under `all` and single modifiers, therefore lies between 16,903 − 6,946 = 9,957 and 16,903.
  - **It is not 0, so T25 does not hold for model v3 on the synthetic inputs.** That is about 1%
    of the in-scope outputs.
- *Causes* (prefix sample of the recorded misses, 300 per file).
  - In-domain `all` misses: 2,439 expanding-character (526 inputs) and 479 other (94 inputs).
  - In-domain single misses: 3,814 expanding (519 inputs) and 470 other (94 inputs).
  - The "other" cells are the same 7 (tool, modifier) spacing cells as in run 1.
- *Reading.* The harmless corpus conforms fully under the UI order. Synthetic inputs that
  exercise unusual characters and value separators expose exactly the two v3 defects that
  model v4 addresses. Run 4 (below) measures v4.

**E12 run 3: result** (Actions run 47678156855, commit `bca2489`; `t25/run-47678156855-1/`).
- *Completeness.* 19 of 20 jobs succeeded. Job 8 was cancelled at the 300-minute job limit. Its
  sub-shard 32 (of 80) lacks its v4 check on S and both checks on S4, and is reported as missing.
  The other 79 sub-shards are complete, with 0 generator errors and 0 unchecked outputs.
- *Harmless (H), v3 and v4.* 108,000 of 108,000 outputs of the registered scenarios lie inside τ⁺,
  identical to run 2.
- *S, v3.* The counts reproduce run 2 on the 79 complete sub-shards.
- *S4 (dense D4 sampling), 79 sub-shards, 1,054,150 outputs.*
  - v3: 19,114 in-domain misses over all scenarios. The recorded sample shows only the spacing
    cause in `all` and single scenarios (303 and 301 inputs, 7 cells).
  - **v4: 14,196 in-D4 misses over all scenarios.** In the recorded misses (15 of 79 files at the
    cap), every in-D4 miss outside `all_model_order` lies in **one profile, makecab**: 8 in `all`
    and 4 in Sed alone, from 11 inputs. The rest are `all_model_order` (L30).
- *Root cause of the v4 misses (residual defect R-v4-1).* Each such variant contains ŉ (U+0149),
  a Sed replacement whose JavaScript upper case is two code units (ʼN).
  - Sed computes its match index on `Content.toUpperCase()`. Once ŉ has been substituted, later
    matches in the same token are shifted, exactly the v3 defect D4 removes for inputs.
  - Restricting the input domain cannot exclude it, because the character is produced by the
    generator.
  - Sed tables containing such characters belong to four Windows profiles: makecab, adfind,
    extrac32 and expand (profile 1).
  - Insertion tables with such characters (ping p2, nslookup, rpcping) cannot misalign Sed,
    because those profiles have no Sed. expand p1 has both.
- *Consequence for the corpus.* Among those four profiles, the only certified ROBUST unit is
  trivial (adfind; no CommandLine atom). No non-trivial certified unit is affected. Evasion
  witnesses on these profiles are model outputs, checked by v4's exact semantics; R-v4-1 concerns
  generator outputs that the model lacks, not the reverse.
- *Exact counts.* Run 4, with amendment A3's counters, gives the in-D4 per-cell counts for S and
  S4.
- *Reading.* T25 holds for v4 on D4 in every profile except the four Sed profiles above (L32),
  as far as runs 2–3 sample it. That is sampling evidence, not proof.

**E12 amendment A3: reporting only** (registered 2026-12-06 19:32 UTC, commit f92198b; heading time corrected, after run 2's results were
seen; disclosed as such).
- Run 2 showed that the per-scenario counters lack a domain split, so the primary count could only
  be bounded.
- `check_membership.py` (and therefore `check_v4.py`) now also counts `<domain>:<result>` per
  (tool, scenario).
- Recorded misses are sampled per (tool, scenario, domain) cell: at most 25 per cell and 3,000
  per file, instead of the first 300 per file.
- Generation, inputs, seeds, membership tests and every criterion are unchanged. The outputs of
  H and S are seed-identical to run 2's, so their counts must reproduce.
- *Run 4* repeats run 3 (inputs H, S and S4; models v3 and v4) with these counters. Run 3 had
  already started when this was registered, so it completes unchanged and run 4 queues behind it.
  Run 3's counts must reproduce in run 4. Run 4 supplies the exact domain split.

**E12 run 4: result** (Actions run 47692039970, commit `f92198b`; `t25/run-47692039970-1/`;
aggregated 2026-12-07 05:42 UTC with the registered `aggregate.py` and `run4_cells.py`).
- *Completeness.* 19 of 20 jobs succeeded. Job 8 was cancelled at the 300-minute job limit after
  pushing its partial results. As in run 3:
  - sub-shard 32 (of 80) lacks S4 entirely, and S's v4 check;
  - the other 79 sub-shards are complete, with 0 generator errors and 0 unchecked outputs.
  The missing sub-shard is reported as missing; it is not imputed.
- *Reproduction.* For every set and model, the totals (outputs, in-domain and out-of-domain
  results) equal run 3's exactly.
- *Exact in-D4 counts in the in-scope scenarios* (`all` = UI order, and single modifiers):

  | Set | Model | In-D4 outputs | In-scope in-D4 misses | Cells |
  |---|---|---|---|---|
  | S4 | v3 | 1,027,360 | 3,320 | 14 (7 tools; the spacing cause) |
  | S4 | v4 | 1,027,360 | **12** | makecab `all` 8, makecab Sed 4 |
  | S | v3 | 1,028,660 | 12,462 | 25 (11 tools) |
  | S | v4 | 513,990 | **7** | makecab `all` 2, makecab Sed 5 |
  | H | v3, v4 | 128,500 | 0 | — |

  - S has fewer in-D4 outputs under v4 than under v3 because D4 excludes inputs that contain
    an expanding character. S4 is drawn inside D4.
  - `all_model_order` (L30, out of scope) adds misses: 14,184 in S4 v4, 7,644 in S v4 and 1,771
    in H.
- *Classification (G1b).* All 19 v4 misses (12 + 7) are accounted for:
  - 17 are recorded in the run;
  - 2 (S, sub-shard 3) fell outside the per-file cap. They were regenerated locally from the
    same inputs, bundle and seeds before this aggregation (`$SP/e12r4/sub3/`) and re-checked
    with v4: 2 in-D4 misses, matching the run's count for that file.
  - All 19 are in makecab, and every one contains ŉ: they are R-v4-1. **No other in-D4 v4 miss
    occurs.**
- *Explicit G1b cells* (CharacterInsertion and `all` of nslookup, ping, rpcping and expand,
  which carry ŉ in their insertion tables): **0 misses** in H, S and S4 (for example S4:
  0/2,470 in each of nslookup, ping and rpcping, and 0/2,460 in expand). The expanding-character
  fix is complete outside Sed.
- *G1b gate: passed.* Every in-D4 v4 miss under the UI order is explained by R-v4-1, with exact
  counts. V5 (below) closes R-v4-1 itself.

## V4-R: re-decision of v3 verdicts under model v4 (registered 2026-12-06 19:35 UTC, commit 203604f, before the full run; heading time corrected from a typed estimate)

- **Why.** E12 run 2 refutes T25 for model v3 on synthetic inputs (two defects). A v3 verdict
  may therefore be unsound for the real generator. The consequence registered in E12 amendment
  A2 is carried out here, before v4's own E12 result (runs 3 and 4) is known. If run 3 or 4
  finds in-D4 misses for v4, V4-R inherits that caveat and the paper says so.
- **Driver.** `experiments/infinity/model_v4/exp_redecide_v4.py`.
  - The v4 model is patched in at run time; the frozen code is unchanged.
  - The v3 local-model shortcut is disabled, because it is not validated against the
    renderer's spacing.
  - The confirmation of counterexamples uses v4's exact per-command semantics.
- **(a) ROBUST units.** Every ROBUST (rule, tool, profile, domain) unit of the v3 E0 full-attacker
  records: 257 trimmed and 254 all.
  - Re-decided under scope (ii) with E10's driver, unchanged. Budget 240 s; jobs 1, at low
    priority beside the running jobs.
  - Outcomes: STILL_ROBUST, FLIPPED_EVADABLE, UNDETERMINED, TIMEOUT or ERROR.
  - The comparison is against E10 (v3, scope (ii)), so v4's effect is separated from the scope
    effect. Results are stratified by L29.
  - Prediction: the 232 trivial units stay ROBUST, since their language is Σ*. The 5
    non-trivial scope-(ii) ROBUST units are re-checked; any flip is root-caused.
- **(b) EVADABLE witnesses.** Every EVADABLE unit's witness is replayed under v4:
  generates4(original, witness), and the original must be in D4.
  - Outcomes: CONFIRMED, NOT_GENERATED, OUT_OF_D4 or ERROR.
  - Units that are not CONFIRMED stay EVADABLE under v3 but are unconfirmed for v4. A
    re-decision of them is registered separately; they are never counted as robust.
- **Smoke test (not in any denominator).** 48 EVADABLE witnesses of the first 40 records: all 48
  CONFIRMED. 3 non-trivial ROBUST units: all FLIPPED_EVADABLE, as under v3 scope (ii) (E10).
- **Certificates.** A STILL_ROBUST unit is re-certified under v4 only if the certificate
  producer can be pointed at the v4 chain. Otherwise v4 verdicts are reported as uncertified
  decisions, and the certified results remain v3's (L31, to be added if so).
- **Outputs.** Private (unit level); aggregates only are published.

**V4-R result** (2026-12-06 19:35–19:57 UTC, code `203604fe2b65`; records private, SHA-256
prefixes `b89f940de920b870` (ROBUST re-decision) and `7807c042dda86317` (witnesses);
aggregates only).
- **(a) ROBUST units: 511 of 511 have the same outcome under v4 as under v3 (E10, scope (ii)).**

  | Domain | Stratum | STILL_ROBUST | FLIPPED_EVADABLE | UNDETERMINED |
  |---|---|---|---|---|
  | trimmed | no CommandLine atom | 232 | 0 | 0 |
  | trimmed | CommandLine atom | 5 | 19 | 1 |
  | all | no CommandLine atom | 232 | 0 | 0 |
  | all | CommandLine atom | 1 | 20 | 1 |

  No timeout and no error. The prediction holds: the trivial units stay ROBUST, and the 5
  non-trivial units certified under scope (ii) stay ROBUST under v4.
- **(b) EVADABLE witnesses.**
  - trimmed: 430 of 457 CONFIRMED under v4; 27 OUT_OF_D4, from 4 rules;
  - all: 451 of 474 CONFIRMED; 23 OUT_OF_D4, from 3 rules.
  - No NOT_GENERATED and no ERROR: every witness whose original is in D4 is also a v4 output.
  - The OUT_OF_D4 units have witnesses whose original contains an expanding character. They
    remain EVADABLE under v3, and are unconfirmed for v4 on D4 until re-decided (registered
    separately if pursued).
- *Reading.* On the SigmaHQ corpus, the two v3 defects that E12 found change no ROBUST verdict
  and no D4 witness. Their effect on the corpus results is limited to the 27 (trimmed) witnesses
  outside D4. This rests on v4 itself conforming; E12 runs 3 and 4 measure that.
- *Certificates.* The certificates remain v3's: the producer is not pointed at the v4 chain.
  The v4 verdicts are uncertified decisions that agree unit for unit with the certified v3
  ones (new limitation L31).

## E2-v4: least repairs under model v4 and scope (ii), as a census (final directive G1f, G2, G5; registered 2026-12-07 01:49 UTC, before any code or run)

- **Question.** E2, E2-R and E2-ext compute least repairs under model v3, for which T25 fails
  (E12 run 2). Are least repairs buildable and certifiable under v4 (D4, respacing) with the
  strongest attacker scope (ii)? Do the OMEGA hardened rules contain them, which is detection
  preservation under v4?
- **Units: a census, not a sample.** Every trimmed (rule, tool, profile) unit whose rule has a
  CommandLine atom (L29), whatever its v3 verdict: 581 units at `9688134`. For units that are
  already robust, the least repair is the language itself. The census removes sampling and
  ordering from the analysis; only resource limits remain.
- **Execution.** 20 GitHub-hosted runners, rule files split by sorted index mod 20, as in
  E0-R. Per runner:
  1. E0's first stage (`exp_universal.py --modifiers all --timeout 240 --jobs 3`, frozen
     code) on the shard's rule files, at `9688134`. This gives the hardened rules H and the
     v3 verdicts. It also replicates E0 on another host: verdict agreement with the v3 records
     is reported as for E0-R (a), with TIMEOUT and ERROR separate.
  2. `exp_certify_v4.py --mode least --domain trimmed --closure --timeout 900` (E2's settings
     under the v4 chain, scope (ii); 5 GiB per worker; no `--save-least`). It runs through a
     census wrapper whose plan is every trimmed unit with a CommandLine atom. There are two
     processes per runner, split by the parity of SHA-256("E2-v4/part/v1/" + json.dumps(key)).
  3. Records are encrypted on the runner (as in E6-A2).
- **Measures** (E2's, per unit and group):
  - VERIFIED least / CHECKER_ERROR / INFEASIBLE;
  - unit timeouts and MemoryError;
  - sizes;
  - closure (E3);
  - `hardened_contains_least` and `hardened_equals_least`;
  - `already_robust_for_tau_plus`.
- **Censoring.** As registered for E2-R: resource-limited units stay in the denominator, the
  reachable bound is reported, and so is the censoring profile. A runner that hits the job
  limit leaves its unfinished units as NOT_RUN, listed by count.
- **Primary.** This census is the primary repair result if at least 90% of the units are
  attempted. E2, E2-R and E2-ext are then secondary (v3 caveat stated). Otherwise all four
  are reported side by side, with their models labelled.
- **Not covered.** Least repairs on the 4 EVADABLE units of the R-v4-1 profiles (makecab,
  adfind, extrac32, expand p1) are computed but excluded from claims (L32).

**E2-v4 run 2: result** (run 47747307657, trigger `fd51e25`, 20 of 20 shards succeeded;
decrypted on A's host; analysed with `e2v4_actions/analyse.py` unchanged; summary
`$SP/e2v4r2_analysis.json`, private).
- Planned 581, records 575, NOT_RUN 6. The attempted share is 99.0%, so **the census is the
  primary repair result**, as registered.
- **Classes:** CERTIFIED 260 (REPAIRED 250, ALREADY_ROBUST 10), RESOURCE_LIMITED 307 (timeout
  276, MemoryError 31), OTHER_ERROR 8 (6 `ValueError: null`, 2 SOLVER_UNKNOWN groups), NOT_RUN 6.
- **Claim set** (the 4 R-v4-1 units excluded, denominator 577; L32 is now closed by V5, but the
  registered exclusion stands): **certified 259 (44.9%)**; reachable bound 98.6%.
- The runner's E0 stage replicates A's v3 verdicts on 573 of 581 units. The other 8 are a
  timeout, an error or missing on one side.
- **Defect: H4 was not measured.** `hardened_contains_least` is absent from every group, so
  the analysis reports "not_compared" for all 249 REPAIRED units in the claim set.
  - *Root cause:* the frozen `exp_universal.py` writes the hardened rule's YAML only when
    benign events are given (`G["benign"]`). The runner's E0 stage was run without them, so
    the census wrapper found no hardened rule.
  - The registration listed the measure. Its absence is a defect of the run script, not a
    result.

**E2-v4 amendment A2: H4 under v4 on A's host** (registered before the run, this commit).
- *Units:* the 250 REPAIRED units of run 2 (all VERIFIED groups). Hardened rules come from A's
  canonical v3 E0 records (`a2c61b3a…`, same SigmaHQ pin `9688134`, same frozen code, run
  with benign events). 185 of the 250 have a hardened YAML. The other 65 have no hardened rule
  (OMEGA's hardening timed out or failed) and are reported as such.
  - Input: `$SP/e2v4_h4_records.jsonl` `1bb7b91934df8dbb…` (private).
- *Run:* `exp_certify_v4_census.py --mode least --domain trimmed --closure --timeout 900`, as
  in run 2. Two processes (`E2V4_PART` 0/2 and 1/2), on A's host, not on runners: the
  hardened rules are unit-level private data (R39).
- *Measures:* per VERIFIED group, `hardened_contains_least` and `hardened_equals_least`,
  split by OMEGA's P3 claim, as in E2. Least-repair outcomes are recomputed and compared with
  run 2's; a difference is reported. A unit that does not finish within 900 s is reported as
  not compared.
- E14 uses these records.

**E2-v4 amendment A3: units that run out of memory** (registered during the A2 run, before any
H4 measure was computed; time is the commit's).
- *What happened.* In part 0 of A2, `[rule withheld].yml` (reg, profile 0)
  ended with `MemoryError` under `exp_certify.py`'s frozen 5 GiB address-space cap. In run 2
  the same unit's least repair finished (177,228 least states, 714 s). A2 adds the H4 check
  (hardened rule against least repair) to the same 5 GiB process, which is the likely cause;
  this is not verified.
- *Rule.* In A2, a unit that ends with `MemoryError` is reported as not compared, like a unit
  that times out, and the count is given.
- *Retry (reported separately, never merged into A2's counts).* After both A2 parts have
  finished, every A2 `MemoryError` unit is run again with `model_v4/e2v4_h4_memretry.py`. That
  is the A2 command with a 10 GiB cap, as a single process with no other experiment running.
  The retry changes nothing else.
  - A unit that finishes there is reported with its 10 GiB cap.
  - A unit that fails again stays not compared.

**E2-v4 A3 retry result (A's host, alone; 2026-12-07 21:34–22:11 UTC, code `2b30e88`; records
`cdceff7d…`, private).**
- The 4 A2 MemoryError units were run again with a 10 GiB cap. None finished:
  - 2 reg units: `MemoryError` again, with no step completed.
  - 1 reg unit and 1 findstr unit: timed out at 900 s. In each, the first group's least
    repair was built and `VERIFIED least`, but the hardened comparison was not reached.
- So all 4 stay *not compared*, and A2's counts are unchanged.

**E2-v4 A2 result: H4 under v4 (A's host; code `9ceac65` for all 250 records; part 0 finished
18:37 UTC, part 1 20:37 UTC; records `b1e5a40a…` and `dc578dea…`, private).**
- *Units.* 250.
  - 230 finished.
  - 20 are not compared: 16 timed out at 900 s and 4 ran out of memory at 5 GiB (amendment
    A3; their retry is reported separately). 18 of the 20 have a hardened rule.
  - Of the 230, 167 have a hardened rule and 63 do not. Their 192 VERIFIED groups are reported
    as having no hardened rule.
- *Least-repair outcomes against run 2.*
  - The 230 finished units have exactly run 2's group outcomes.
  - The 20 others finished in run 2 and hit a resource limit here, where the H4 step shares the
    unit's budget.
  - No outcome changed.
- **H4, hardened ⊇ least, per VERIFIED group, split by OMEGA's P3 claim** (P3 as OMEGA
  claimed it under its own model, v3 scope (i)):

  | OMEGA P3 | Groups | H ⊇ least | of which H = least (H5) | H ⊉ least | Units with a group H ⊉ least |
  |---|---|---|---|---|---|
  | true | 135 | 103 | 14 | **32** | 31 of 111 (29 rules) |
  | false | 130 | 58 | 43 | 72 | 51 of 52 |
  | undecided | 4 | 0 | 0 | 4 | 4 of 4 |

- *Against E2 (v3, scope (i)).*
  - There, all 119 P3-true groups contained the least repair.
  - Under v4 and scope (ii), 32 of 135 P3-true groups do not. For each of them the producer
    reports a word of the least repair that H misses (rendered with representative characters).
  - The 32 groups span 15 tools; reg has the most (5).
  - In 21 of the 32 words, no character is outside printable ASCII. 9 have a non-ASCII
    character, and 2 have a control character or whitespace other than a space.
- *Reading.*
  - OMEGA's P3 claim is a v3, scope (i) guarantee. For 31 of the 111 P3-true units it does
    not carry over to the v4 attacker with scope (ii).
  - E2-v4 changes the model and the scope together, so this result does not say which change
    causes a given miss.
  - The containment test is the producer's automaton inclusion. Unlike the least-repair
    verdict, it is not certificate-checked.
  - So: where OMEGA claims P3, its hardened rule contains the v4 least repair in 103 of 135
    groups (76%). The certified least repair remains the reference under v4.

**E2-v4 amendment A1: runner image** (registered 2026-12-07 04:09 UTC, before any E2-v4 outcome;
time is the commit's).
- **What happened.**
  - Run 47732253863 (trigger dae22ec) started at 04:05 UTC.
  - The first three jobs (shards 0, 8, 12) failed in the preparation step, before any rule was
    processed: `E: Package 'ocaml-nox' has no installation candidate`.
  - The cause: `ubuntu-latest` now resolves to an Ubuntu 26.04 image, which has no `ocaml-nox`.
    A's smoke tests ran on A's host, so they could not catch this.
  - The run was cancelled. No record was produced; there is nothing to report from it.
- **Change.**
  - `runs-on: ubuntu-24.04`, the OS of A's host.
  - Install the `ocaml` package, which provides OCaml 4.14.1 on A's host, with its version
    printed.
  - `pcc-check`'s SHA-256 is printed as before and is compared with the hash of the A, B and
    C builds (`3cd4df69…`). A different hash is reported; the checker's source is unchanged.
- **Unchanged.** Everything else in the registration and in `run_shard.sh`.
- Run request 2.

## E12-O: order independence of the non-trivial ROBUST verdicts (L30; final directive G1d; registered 2026-12-07 01:46 UTC, before any code or run)

- **Question.** τ⁺ applies the modifiers in the UI's default order. The UI lets the user
  reorder them (L30). Do the non-trivial ROBUST verdicts hold for every order?
- **Units.** Every ROBUST unit whose rule has a CommandLine atom:
  - under model v4 with scope (i): the v3 E0 units, 25 trimmed and 22 all;
  - under model v4 with scope (ii): the V4-R STILL_ROBUST units.
- **Method.** Inside the frozen decision, for every term (Lv, Lt) that the decision finds
  robust, with model v4 (`exp_redecide_v4.apply_patches`, local shortcut disabled):
  1. **Closure.** I₀ = marked(Lt ∩ domain), using v4's marking (BMP, D4). Then
     I_{k+1} = I_k ∪ ⋃_i D_i(I_k) over all modifier stages D_i, with the over-approximating
     images, for up to 4 rounds. A fixpoint is detected by inclusion.
     - At a fixpoint, I is closed under every stage. So every sequence of stages, in any order
       and with any repetition, maps I₀ into I.
     - If Erase(Respace(I)) ⊆ Lv, the term is **ORDER_FREE**. This is sound by induction on
       the sequence.
  2. **Permutations.** Otherwise, every permutation of the profile's stages, each applied once
     (what the UI allows), is checked by the over-approximating chain:
     - **ORDER_FREE_PERM** if every permutation's image is included in Lv;
     - **ORDER_DEPENDENT** if some permutation's is not. The counterexample is an
       over-approximation, so the claim for that unit is narrowed to the UI order. It is not
       counted as an evasion.
     - **UNDECIDED** if any step hits a resource limit (time, states).
  - A unit's outcome is the weakest outcome over its terms.
- **Effect on claims.**
  - ORDER_FREE and ORDER_FREE_PERM units are reported as robust for every modifier order.
  - The others are reported as robust for the UI's default order only.
- **Budget.** 900 s per unit, 3 GiB. A's host.

**E12-O amendment A1: GitHub-hosted runners, larger budget** (registered in commit 22d4ef7,
2026-12-07 02:25 UTC, before any A1 outcome; heading time corrected from a typed 02:32; the A0
run on A's host had produced one record).
- **Why.**
  - A0's first unit (scope (i), trimmed) reached the 900 s limit: UNDECIDED, timeout. A0's
    record does not say where it stopped.
  - A smoke test of the closure on another unit, at 60 s per term, ended in closure round 1. So
    most A0 units would probably end UNDECIDED, and A0 would take about 13 h on A's loaded host.
  - A0 was stopped at 02:23:24 UTC, after that one record. No other A0 outcome exists.
- **What changes.**
  - The runner, `experiments/infinity/e12o_actions/` with workflow `.github/workflows/e12o.yml`:
    18 runners × 3 processes, 54 parts.
  - Units are rebuilt on the runner, not read from the private records. The public input is the
    list of the 7 rule files that hold the 53 units (`rules.txt`, rule names only, no verdicts).
  - Every (rule, tool, profile, domain) unit of those rules, 54 in all, is sorted and dealt round
    robin, so one unit goes to each part.
  - Each unit is decided under v4: first scope (i), then scope (ii). Every ROBUST outcome is
    order-checked with the method above.
  - The unit list covers all 47 scope-(i) units of A0, checked on A's host. The scope-(ii) units
    are V4-R's STILL_ROBUST ones, selected at analysis time from the decrypted records.
  - A unit decided on a runner that is not ROBUST in v3 or V4-R is reported separately. It is not
    an E12-O unit.
- **Budget.**
  - The decision has a 900 s alarm. The order check has a separate 3,600 s alarm per term.
  - 4.5 GiB per process.
  - No step starts later than 330 min after the runner script starts. A step not started is
    NOT_STARTED, counted with UNDECIDED and never as ORDER_FREE.
- **Record additions.** On a timeout, each record holds the phase reached:
  - the step (decide, closure or permutations);
  - the closure round;
  - the number of permutations checked.
  Records are encrypted on the runner, as for E6-A2.
- **Unchanged.** The method, the outcome classes, the claim rules, the frozen code, and v4's
  patches.
- **Smoke tests (not in any denominator).**
  - One rule at 60 s per term: the terms end UNDECIDED in closure round 1.
  - A runner-script smoke on A's host with a 30 s deadline found a crash (StopIteration: wrong
    profile index), which is now fixed. That smoke ran three processes at once and exhausted
    the host's memory. The kernel killed E13's capture process (exit 137) at about 02:22 UTC;
    see E13.
  - After the fix, part 16 alone: scope (i) ROBUST, then UNDECIDED at 30 s; scope (ii)
    EVADABLE, as V4-R found for that unit.

**E12-O A1: result** (run 47735500768, trigger `22d4ef7`, 18 of 18 shards; decrypted on A's host
into a private directory with `actions_decrypt_all.sh`, analysed with `e12o_actions/analyse.py`
(f82a843) unchanged; 108 runner records, 0 duplicates).
- *Helper fix, disclosed.* The decrypt helper stopped after the first shard: its record-hash
  check looked for `*_records.jsonl`, but E12-O's files are `order_records_part*.jsonl`, and the
  glob failure ended the script under `set -e`. This was fixed by tolerating the missing match.
  The shards' `env.txt` carry log hashes, not a record hash, so no record hash was checked.
- **Outcomes, 53 E12-O units:**

  | Scope, domain | ORDER_FREE | ORDER_FREE_PERM | ORDER_DEPENDENT | UNDECIDED |
  |---|---|---|---|---|
  | (i) trimmed (25) | 2 | 3 | 0 | 20 |
  | (i) all (22) | 2 | 3 | 0 | 17 |
  | (ii) trimmed (5) | 0 | 0 | 0 | 5 |
  | (ii) all (1) | 0 | 0 | 0 | 1 |

  - **5 trimmed scope-(i) units are robust for every modifier order** (schtasks and wmic
    ORDER_FREE; bitsadmin, nltest and tasklist ORDER_FREE_PERM). The same holds in the all
    domain.
  - **No unit is ORDER_DEPENDENT.** Every other unit hit the 3,600 s per-term limit, almost
    all in the permutation phase (phases recorded per unit).
  - None of these units is on ipconfig or nslookup, the profiles of the e12v6 defects C1 and
    C2.
- 55 runner records are outside the E12-O units. Most are scope-(ii) decisions of units that
  V4-R does not hold ROBUST. They are reported apart and not counted.

**F-ORD amendment A4 (registered before the runs, this commit).** Per F-ORD item 3, the
UNDECIDED E12-O units are re-decided under v6 to give their default-order verdict:
- 37 scope-(i) decisions (20 trimmed, 17 all) and 6 scope-(ii) decisions;
- `exp_redecide_v6.py`, 900 s, 3 GiB, on A's host, two processes (scope (i) and scope (ii));
- a v6 ROBUST is claimed for the default order only. An EVADABLE on a shifty profile follows
  A3.

## E13: real-generator realisability of EVADABLE witnesses (registered 2026-12-07 01:42 UTC, before any E13 code or run; author decision D6)

- **Question.** RuleProof's EVADABLE verdicts rest on witnesses that are outputs of its exact
  per-command semantics, confirmed by trace replay. Does the *real* ArgFuscator generator
  (bundle `aeca415`, identical to E12) produce, from the same original, an output that the
  rule misses?
- **Units.** Every EVADABLE (rule, tool, profile, domain) unit of the v3 E0 records: 457
  trimmed and 474 all, 931 in total (the V4-R witness set).
- **Event.** Each unit's decision is re-run with the frozen code. The concrete event that the
  exact confirmation (`universal._confirm`) built for the original is captured. If the re-run
  gives a different original or witness, the re-run pair is used and the unit is flagged
  REDECIDED. A unit for which no event is captured is NO_EVENT, reported and not counted as
  realised.
- **Generation.** The real bundle, in E12's harness, with the unit's profile (JSON index =
  RuleProof's profile index) and modifier settings, UI order. Two scenarios:
  - **S1:** only the modifiers in the witness's recorded `mechanisms`, in UI order. Enabling a
    subset is a legal UI configuration, so this is inside the attacker model. With an empty
    set the output is the tokenise-and-render output, generated once.
  - **S2:** every modifier of the profile (`all`, UI order).
  - N = 500 outputs per unit and scenario. Seeds are FNV-1a("E13/v1|<unit key>|<scenario>|<i>").
- **Measure.** An output x *evades* if RuleProof's matcher returns False on the captured
  event with CommandLine := x. The matcher agrees with pySigma on the tested events (E4, E7
  smoke). A matcher error counts as not evading. Per unit:
  - REALISED: some output in S1 ∪ S2 evades;
  - EXACT_HIT: some output equals the recorded witness;
  - NOT_FOUND: no evading output in 2 × 500 draws. This is **inconclusive**. It is never
    counted as refuting the witness, and never as realised.
- **Analysis.**
  - The share REALISED among units with an event, with a 95% Clopper–Pearson interval, by
    domain;
  - by mechanism set and by the L29 stratum;
  - rule-level counts beside unit-level counts (clustering);
  - EXACT_HIT is secondary.
  - Outputs that evade under the real generator but that RuleProof's exact semantics does
    not generate (`generates`) are counted. Such outputs would be T25 misses and go to the
    E12 root-cause process.
- **Prediction.** Most units are REALISED, above all those whose mechanisms are
  QuoteInsertion, CharacterInsertion, RandomCase or OptionCharSubstitution. NOT_FOUND
  concentrates on witnesses that need several rare choices at once.
- **Effect on claims.**
  - The abstract's "generator evasion" wording stands only for REALISED units.
  - The rest are stated as evasions within the model's exact semantics, with the NOT_FOUND
    count reported.
- **Host and confidentiality.** A's host, low priority. Originals, events and outputs stay
  private (R39); only aggregates are published.
- **Incident (2026-12-07, disclosed before any E13 outcome).**
  - The capture stage (`e13_capture.py`) was killed by the kernel for lack of memory at about
    02:22 UTC (exit 137). The cause was A's E12-O A1 smoke test. 371 records were complete; all
    parse.
  - The capture was restarted at 02:24 UTC on the same file. It skips the keys already
    recorded, so no unit is counted twice and the inputs do not change. A killed unit that left
    no record is simply re-run.

- **E13 result, registered run (recorded 2026-12-07 by A; check pipeline 04:06–04:25 UTC).**
  - *Capture.* 931 units; 929 CAPTURED with the recorded original and witness; 0 REDECIDED;
    2 NO_EVENT (netsh p0, both domains: the re-run decision timed out at 240 s, A's host under
    load). Capture SHA-256 `ec58170faefad1d2b0d2ceb95ee32a06cf7496946c3a53b0634faaf55c11a028` (private). *Disclosure:* the event is taken from
    `UniversalResult.event` of the re-run decision (both decision paths), i.e. the event of the
    EVADABLE result, not from a separate call of the `universal._confirm` wrapper that the
    registration names. For CAPTURED units the re-run's original and witness equal the recorded
    ones.
  - *Generation.* 929 units × (S1, S2), N = 500, 0 tokenisation failures. Outputs (private)
    SHA-256 `af966dc6717c137dadf4c5e1151d95fcec8967635961bcca4555668de1f783c0`; records
    `d283c71822447867011d99f2744a402f0031571b3ad400550b2df43f48143011`. A 20-unit dry run
    with N = 20 tested the pipeline before the run and is not counted.
  - *Realisability:*

    | Domain | Units with an event | REALISED | NOT_FOUND | Share REALISED (95% Clopper–Pearson) | EXACT_HIT | Rules with a REALISED unit |
    |---|---|---|---|---|---|---|
    | trimmed | 456 | **456** | 0 | 100% [99.19, 100] | 232 | 305 |
    | all | 473 | **463** | 10 | 97.9% [96.15, 98.98] | 263 | 306 |

    By the witness's mechanism set, every trimmed cell is fully REALISED (QuoteInsertion 219,
    RandomCase 62, Sed 55, OptionCharSubstitution 36, empty set 19, …). The 10 all-domain
    NOT_FOUND units are 9 with an empty mechanism set and 1 with CharacterInsertion.
  - *Outputs outside the exact semantics (`generates`, up to 5 per unit).* Trimmed: 2,206 of
    2,206 evading outputs checked are inside. All: 2,213 inside and 10 outside, from 2 units
    (net p0 and nslookup p0, 5 each).
  - *Against the prediction.* Most units REALISED: met. NOT_FOUND concentrates on witnesses that
    need several rare choices: met for the CharacterInsertion unit (A2); the 9 empty-set units
    were not predicted and are a harness defect (A1).
- **Amendment A1: harness defect, found after the outcome (registered 2026-12-07 04:30 UTC, commit f66f16c,
  before the A1 rerun). A post-outcome correction, labelled as such.**
  - *Defect.* ArgFuscator's UI trims the input (`GetInputCommand`: `value.trim()`, code.ts),
    and §2.3 of the manuscript models this. E12's harness, which E13 reuses, passes the
    command to `Modifier.CommandTokenise` without the trim. E12 is not affected: its inputs
    (`make_inputs.py`) never start or end with whitespace. In E13, 105 all-domain units have
    an original that differs from its JavaScript trim. No trimmed-domain unit is affected
    (D_trim has no surrounding whitespace by definition).
  - *What the defect explains.* 9 of the 10 all-domain NOT_FOUND units have an empty
    mechanism set and an original that ends in a tab or in space + U+00A0. Their witness is
    the trimmed original. Both models (v3 and v4) generate it, as the trim is modelled. The
    harness rendered the untrimmed original. Both units with OUTSIDE_exact outputs (net p0,
    nslookup p0, 5 outputs each) also have an untrimmed original (trailing tab; trailing
    space after an unbalanced quote). Their outputs keep the surrounding whitespace, so they
    are not outputs of the generator as the UI runs it.
  - *A1 rerun.* For the 105 affected units only: the same pipeline and seeds, with command
    := JavaScript `trim(original)`. The same measures as above, applied to every evading
    output (not only 5): `generates` is asked under v3 and under v4 for both the original
    and its trim.
  - *Reporting.* The registered result (untrimmed harness) is reported unchanged. The A1
    result is reported beside it as the corrected all-domain figure, marked "post-outcome
    correction". Any A1 output outside both models' exact semantics is a T25 miss on a D4
    original and goes to G1b; it is root-caused, not explained away.
  - *Remaining NOT_FOUND unit (arp p1, CharacterInsertion).* Its original has no surrounding
    whitespace, so A1 does not change it. It is root-caused separately and reported as
    NOT_FOUND (inconclusive).
  - **A1 result (recorded 2026-12-07 05:38 UTC; post-outcome correction).** 105 of 105 units rerun with
    trim(original). 0 tokenisation failures. Outputs (private) SHA-256
    `95c87541b404c836bacd363c1c86f49124efddb922de935255bce5d153aa2cb9`; records
    `83f206292006573b9e020f4490ced01e25baa542da1acf432c80ff732ecb1c6a`.
    - **105 of 105 REALISED**, EXACT_HIT 101. This includes the 9 whitespace NOT_FOUND units and
      the 96 untrimmed units that were REALISED from the untrimmed input.
    - **Every one of the 36,528 distinct evading outputs is generated from its original by
      RuleProof's exact semantics, under v3 and under v4.** No output is outside, so A1 finds no
      T25 miss. The 10 OUTSIDE_exact outputs of the registered run (net p0, nslookup p0) were
      artefacts of the untrimmed input, which the UI never passes to the generator.
    - *Corrected all-domain figure.* 472 of 473 units with an event are REALISED under the
      registered N, 99.8% [98.83, 99.99] (Clopper–Pearson 95%). The remaining unit (arp p1) is
      NOT_FOUND at N = 500 and realised at N = 10⁶ (A2, post-hoc).
    - Over both domains, 928 of 929 units with an event are REALISED with the UI's input handling
      (99.89% [99.40, 99.997]). No real-generator evading output checked lies outside the model's
      exact semantics: 40,491 checked (2,206 trimmed and 1,757 all-domain in the registered run,
      at most 5 per unit, for units A1 does not replace; 36,528 in A1).
- **Amendment A2: targeted post-hoc check of the arp unit (registered 2026-12-07 04:35 UTC, commit 1bf4024,
  before the run). Post-hoc, reported apart from the registered result.**
  - *Root cause, from the rule and the generator source.* The witness does not break a
    selection. It makes the command line enter the rule's false-positive filter
    (`ParentImage|endswith '\java.exe'` and CommandLine contains all of `sc query` and
    `ADManager Plus`). It needs CharacterInsertion to insert exactly one space after two fixed
    characters of one token, and nothing after 13 others. Under the profile's settings
    (probability 0.3, 7 characters, offset 3) the chance per S1 draw is
    0.7¹³ × (0.3 × 1/7 × 0.73)² ≈ 9.5 × 10⁻⁶. So the chance of finding it in 500 draws is
    about 0.5%. NOT_FOUND was the expected outcome under the registered N, which is what the
    registration's prediction says about witnesses that need several rare choices.
  - *Check.* The same harness and unit, S1 only, N = 1,000,000 draws, seeds
    FNV-1a("E13/A2|<uid>|S1|<i>"). Expected about 9.5 evading draws. The outcome is reported
    as found or not found, with the count. Whatever it is, the registered result keeps this
    unit as NOT_FOUND.
  - **A2 result (2026-12-07 04:40 UTC).** 1,000,000 draws, 0 errors, 931,439 distinct outputs
    (private, SHA-256 `f692d0ad566a9a0de2610fc1977466e83dd7d34bffdffb8b932cd0ff97eff4be`).
    **11 draws evade** (expected 9.5), as 2 distinct outputs: the recorded witness itself
    (10 draws) and the witness followed by an inserted U+030E (1 draw). Both are inside
    RuleProof's exact semantics (`generates` True). The real generator therefore realises this
    witness, at the rate the model's probabilities predict. The registered result still lists
    the unit as NOT_FOUND; this is a post-hoc check.

## E15: minimal-mechanism census (elevation item X1; registered 2026-12-07 05:18 UTC, commit af9cd36, before any E15 code or run)

- **Question.** Which single obfuscation, used alone, defeats which rules? The witnesses' recorded
  mechanism sets are upper bounds on what an evasion needs (B, `stats/WITNESS_MECHANISMS.md`).
  E15 decides the question exactly, per unit and modifier.
- **Population.** All 581 trimmed-domain units (rule, tool, profile) whose rule has a CommandLine
  atom (L29 stratum), model v3, attacker scope (i). That is E0's census: 457 EVADABLE, 25 ROBUST
  and 99 undecided under the full attacker. The units are rebuilt on each runner from the
  public rules and models (`eu.tasks`, `has_cmdline_atom`), so no private record leaves A's host.
- **Attacker.** For each unit, each modifier m that the profile uses (`ToolProfile._uses` with
  every modifier enabled): the attacker enables only m in the UI (`ENABLED = {m}`; other
  modifiers are off). 2,995 (unit, modifier) decisions in total.
- **Decision.** `universal.universal_robustness` (frozen), scope (i), trimmed domain, 240 s and
  3 GiB per decision (E0's budget). Outcomes: ROBUST, EVADABLE (witness replayed by the
  procedure, as in E0), UNDETERMINED (split into memory and refinement), TIMEOUT, ERROR, and
  OUT_OF_DOMAIN. OUT_OF_DOMAIN is the model's refusal when a modifier with probability 1 would
  be disabled; it occurs on profiles with a forced modifier, 31 units, and is reported, not
  hidden.
- **Monotonicity, used and checked.** τ under {m} ⊆ τ under all modifiers. Hence:
  - EVADABLE under {m} implies EVADABLE under the full attacker.
  - ROBUST under the full attacker implies ROBUST under {m}.
  - Any violation of either is a defect and is reported as a blocker.
  - Units undecided under the full attacker that become EVADABLE under some {m} are reported as
    newly decided EVADABLE, with that justification. They are never relabelled in E0's records.
- **Measures and analysis** (C writes the analysis script before any outcome):
  - per modifier: units and rules (clustering) evaded by m alone, among units where m applies;
  - per unit: the set of single modifiers that suffice; "combination needed" when the unit is
    EVADABLE under the full attacker and every single modifier is decided ROBUST;
    "unresolved" otherwise;
  - the shares of the 457 EVADABLE units evaded by one modifier alone and needing a
    combination, with rule-level counts;
  - the undecided units resolved by monotonicity;
  - the monotonicity check.
  Counts on a census; no intervals.
- **Prediction.** QuoteInsertion or RandomCase alone evades most EVADABLE units (most witnesses
  use one of them). A minority needs a combination. Some of the 99 undecided units resolve as
  EVADABLE.
- **Host.** 20 GitHub-hosted runners, 3 processes each, decisions dealt round robin by sorted
  key (`experiments/infinity/e15/`, `.github/workflows/e15.yml`). Records are encrypted on the
  runner (R39). Deadline: no decision starts after 330 min.
- **Smoke test (not counted).** 4 decisions on A's host (`--limit`), to test the record format
  and the EVADABLE path (replay CONFIRMED). The decision list has 2,995 entries, SHA-256 prefix
  `d238eb2b72a7c7c3`.
- **Record format** (one JSON line per decision): `key` [rule, title, tool, profile, "trimmed"],
  `modifier`, `verdict`, `reason`, `seconds`, `valuations`; for EVADABLE also `original`,
  `witness`, `replay`, `mechanisms`.
- **Use in the paper.** §8.1 (RQ1, root causes) and the detection-engineering implications. A v3
  result: V4-R found v4 verdicts identical on the full attacker. It is not re-run under v4
  unless a reviewer-relevant difference is expected.

**E15: result** (run 47755831115, trigger `82bb4c0`, 20 of 20 shards; decrypted on A's host;
analysed with C's `experiments/infinity/e15/analyse.py` (C's branch, commit 09f4a41, 07:22 UTC,
written before any record was decrypted; only A holds the key), run unchanged; summary
`8b3803ba3c320799…`, private, per-unit table private (R39)).
- *Inputs.* The decision list was rebuilt: 2,995 decisions, SHA-256 `d238eb2b…`, as
  registered. There were 2,995 records, 0 missing, 0 duplicates, 0 unexpected, and 0 problems
  reported. v3 records `a2c61b3a…`. All 942 EVADABLE decisions were replay CONFIRMED.
- *Decision outcomes.* ROBUST 1,135; EVADABLE 942; UNDETERMINED 505 (refinement 488, memory 6,
  other 11); TIMEOUT 334; ERROR 79 (memory 33).
- **The 457 full-attacker EVADABLE units:**
  - **404 (88.4%) are evaded by one modifier alone**, in 280 of 306 rules;
  - 3 need a combination (every single modifier ROBUST), in 3 rules, 2 of which need a
    combination for every unit;
  - 50 are unresolved (some single-modifier decision undecided).
- **Per modifier** (units evaded alone among the 457; rules; units where it is the only
  sufficient modifier):

  | Modifier | applies to | evades alone | rules | only sufficient |
  |---|---|---|---|---|
  | QuoteInsertion | 525 | 361 | 262 | 153 |
  | OptionCharSubstitution | 400 | 122 | 92 | 3 |
  | Sed | 360 | 105 | 95 | 12 |
  | RandomCase | 578 | 86 | 37 | 9 |
  | CharacterInsertion | 119 | 68 | 67 | 1 |
  | FilePathTransformer | 440 | 44 | 32 | 0 |
  | Shorthands | 157 | 34 | 32 | 0 |
  | Regex | 193 | 24 | 19 | 1 |
  | UrlTransformer | 113 | 12 | 9 | 0 |
  | ReorderArgs | 110 | 3 | 6 | 0 |

  (The applies and rules columns count all 581 units; "evades alone" counts the 457.)
- **Monotonicity: PASS.** 0 of the 25 full-ROBUST units are EVADABLE under a single modifier.
- **Undecided units resolved by monotonicity:** 28 of the 99 undecided units (12 rules) are
  EVADABLE under one modifier, so they are EVADABLE under the full attacker. They are reported
  as newly decided; E0's records are not relabelled.
- **Prediction.** QuoteInsertion or RandomCase alone evades 380 of 457 (83.2%). "Most" held,
  carried by QuoteInsertion. RandomCase alone is much weaker than predicted (86), because
  Sigma's matching is case-insensitive by default.
- **Order independence (F-ORD).** A single-modifier attacker has one order. So these 404 + 28
  evasions hold in the default order and in every order, independently of v6 and v7.

## G4-X: replay of D's blind witnesses through RuleProof (registered 2026-12-07 05:53 UTC, commit 59387a3, after unblinding and the aggregate cross-tabulation, before any witness is replayed)

- **Context.** D's results (private commit `f0fdb1d`, SHA-256 `e741cf78…7cdd`) were locked
  before the key was released.
- **Aggregate cross-tabulation** (key verdict, then D's), over 900 decisions (450 units × 2
  domains):

  | Key | D | Decisions |
  |---|---|---|
  | ROBUST | ROBUST_PROVED | 464 |
  | ROBUST | NO_EVASION_FOUND | 47 |
  | EVADABLE | EVADABLE | 178 |
  | EVADABLE | NO_EVASION_FOUND | 125 |
  | UNDETERMINED | EVADABLE | 28 |
  | UNDETERMINED | NO_EVASION_FOUND | 56 |
  | TIMEOUT | NO_EVASION_FOUND | 2 |

  **No decision is ROBUST in the key and EVADABLE for D.**
- **Replay (this registration).** Every one of D's EVADABLE witnesses (206 files) goes through
  RuleProof's own components, independently of D's code:
  1. RuleProof's matcher on D's event: the rule matches with D's base command line and does
     not match with D's obfuscated one;
  2. the domain of the key's decision (`trimmed`: the base is in the trimmed set; D4 for v4);
  3. v4's exact per-command semantics, `generates4(profile, base, obfuscated)`. On the four
     R-v4-1 profiles v4's exact semantics is used, not v5's over-approximation.
- **Outcomes.**
  - CONFIRMED: all three hold.
  - MATCHER_DISAGREES: RuleProof's matcher differs from D's on either event. These are root
    caused, as an L21 binding question.
  - OUT_OF_DOMAIN.
  - NOT_GENERATED: the witness is not in v4's exact semantics. Either D's port has an output
    the model lacks (a T25 question, checked against the real generator only with the
    existing E13 harness, strings only), or D's port is wrong.
  - ERROR.
- **Consequences, fixed now.**
  - A CONFIRMED witness on one of the 28 units the key leaves UNDETERMINED decides that unit as
    EVADABLE. It is reported as decided by a cross-witness, apart from RuleProof's own
    decisions, and changes no earlier count retroactively.
  - Every 125 EVADABLE/NO_EVASION_FOUND decision is D's to root-cause in WS-D3: it replays
    RuleProof's witness in its own port. A RuleProof witness D's port rejects is a
    contradiction and gets a root cause on both sides.
- **Records.** Unit-level records are private. Only aggregates are published here.

**G4-X: result** (A's host, 2026-12-07 06:00 UTC; `g4_cross/replay_d_witnesses.py`; SigmaHQ
`9688134`, ArgFuscator `aeca415`; records `$SP/g4x/`, private).
- *Disclosure.* A first pass used the wrong SigmaHQ checkout (`552f3fee`, E0-R's). It lacked 3
  of the key's rule files (6 ERROR) and had a different version of another rule (2
  MATCHER_DISAGREES). The rerun at the project's pin `9688134` is the result.
- *206 D witnesses* (key verdict: outcome):
  - EVADABLE: **152 CONFIRMED**, 22 NOT_GENERATED, 4 OUT_OF_DOMAIN. The 4 are the documented
    tokeniser re-spelling exclusion; the script records them as ERROR with that OutOfDomain
    message.
  - UNDETERMINED: **28 CONFIRMED**.
  - **0 MATCHER_DISAGREES.**
- *The 28 UNDETERMINED units* (14 units × 2 domains) are decided EVADABLE by D's witnesses.
  Each witness is confirmed by RuleProof's own matcher and v4's exact semantics in the UI order.
  They are reported as cross-witness decisions, apart from RuleProof's own counts.
- *Root cause of the 22 NOT_GENERATED* (11 units × 2 domains; net, netsh, powershell). **D's
  clean-room port applies the modifiers in the order of the profile file, not in the UI's
  order** (alphabetical class registration, which RuleProof models).
  - Mechanical check: with `ToolProfile.ordered` patched to the profile-file order, v4's exact
    semantics generates all 22.
  - Source evidence: Shorthands writes the lower-cased prefix (`NormaliseArgument`). In the UI
    order it runs after RandomCase and QuoteInsertion, so an upper-case quoted shortened word
    (for example `T"R"A"C"` for `trace`) cannot come from the UI order.
  - This is L30's scenario (`all_model_order`). It is not a T25 defect, and no verdict depends
    on it: all 11 units are EVADABLE in the key, with 152 of their kind confirmed.
- *Consequence for WS-D3.*
  - D's attacker differs from RuleProof's in modifier order. D's NO_EVASION_FOUND and
    ROBUST_PROVED outcomes are therefore for the profile-file order. Agreement on ROBUST stays
    meaningful for the 232 units without a CommandLine atom (robust under every order).
  - For the others, cross-order agreement is reported as such.
  - D is asked to confirm the UI order from the upstream source independently (finding for
    D's FINDINGS, MN-7).

## F-ORD: the UI's default modifier order is the profile file's order (finding and resolution plan; registered 2026-12-07 06:05 UTC, commit 7949f7a, before E12-O A1's records are read)

- **Finding.** ArgFuscator's web UI applies the modifiers in the profile file's order, not
  alphabetically.
  - Every way of choosing an executable applies its profile through
    `ApplyTemplate`: the template menu via `SetProfile`, the profile menu, and the entry
    pages. `ApplyTemplate` checks each modifier of the profile and moves its option box to
    position i in the profile's order (`src/Types/Json.ts`, `moveItem(…, i++)`, commit
    `aeca415`).
  - Generation applies the checked options in document order (`code.ts`,
    `querySelectorAll(…:checked)`).
  - So the default order is the profile file's. Alphabetical class-registration order holds
    only on a page where no profile has been applied. A user can still reach it, or any
    other order, by dragging the options.
- **Empirical confirmation** (A, 2026-12-07 06:05 UTC).
  - The pinned UI was compiled from `aeca415` with the site's tsconfig. TypeScript 6's added
    `"use strict"` line was removed, because the site's code does not load under strict mode.
  - It was loaded in headless Chromium, and the netsh, net and powershell profiles were
    applied. The checked options' document order equals the profile file's order in all three.
  - No command was obfuscated.
- **Credit and correction.**
  - D's clean-room port uses the profile order. G4-X's 22 NOT_GENERATED witnesses exposed the
    difference.
  - E12 amendment A1's statement "loading a profile does not reorder the options" is wrong.
    So is the derived claim that τ (alphabetical) is the UI's default order (manuscript §2.3
    and §8.3, L30, T25's wording).
  - What stays true:
    - every alphabetical-order output is a real generator output for a user who drags the
      options into that order (E13 realised the evasions in that order);
    - E12's `all_model_order` scenario is exactly the default order.
- **Consequences.**
  - *EVADABLE claims* hold for an attacker who may choose the order. Under the default order
    alone they are not established; they are re-decided (item 3).
  - *ROBUST claims* about the default order are not established by alphabetical-order
    decisions, unless the unit is order-free (E12-O: robust under every order and every
    repetition, given each single stage's soundness, which E12's single-modifier scenarios
    test).
  - *T25 for the default order* is E12's `all_model_order` scenario. v4 misses there were
    expected, because v4 composes the stages alphabetically.
- **Resolution plan (registered now).**
  1. *Attacker statement.* The attacker is the generator under **any** order of the profile's
     modifiers (the UI allows reordering), with the default (profile-file) order named
     explicitly. A ROBUST claim requires every order. An EVADABLE claim needs one reachable
     order, stated with the order used.
  2. *Model v6 (default order)* = v5 with `ToolProfile.ordered` returning the profile-file
     order, as a wrapper; frozen code is untouched. Conformance of v6 is tested on E12's
     `all_model_order` outputs, regenerated from E12's inputs, bundle and seeds as in V5
     check 2:
     - H on A's host;
     - S and S4 on A's host or on runners when the pool frees.
     The primary measure is in-D4 v6 misses in `all_model_order`. Each is root-caused.
  3. *Verdicts.*
     - ROBUST, every order: E12-O A1's ORDER_FREE or ORDER_FREE_PERM units are claimed robust
       for every order. The others are re-decided under v6, giving the default-order verdict.
       Where that is ROBUST but not order-free, the claim is narrowed to the stated orders.
     - EVADABLE, default order: every EVADABLE unit of the E2-v4 population is re-decided
       under v6 (runners, E0's driver, registered settings). Units EVADABLE only under the
       alphabetical order are reported as "evadable by reordering".
  4. *Text.* §2.3, §8.3, L30, T25's statement and the abstract are corrected. This entry is
     cited as the correction.
- **Amendment A1 (registered 2026-12-07 06:09 UTC, commit 244dffc, before any v6 result).**
  - Before re-deciding, every recorded EVADABLE witness (E0's v3 records `out/v3/universal/universal_records.jsonl`,
    `a2c61b3a…`, both domains, 931 witnesses)
    is replayed under v6's exact semantics (`model_v4/v6_witness_replay.py`, A's host).
  - DEFAULT_ORDER means the evasion exists in the UI's default order, as it stands.
  - Only NOT_IN_DEFAULT_ORDER, OUT_OF_DOMAIN and ERROR units go to the v6 re-decision.
  - On the four shifty profiles, v6's semantics over-approximates, so a replay there
    (SHIFTY) is not counted as default-order evidence; those units are re-decided.
  - Expectation, stated for transparency and not a criterion: most witnesses use at most one
    modifier (E13 capture, trimmed: 417 of 456). Those replay in any order whenever the other
    modifiers can leave the token unchanged.
- **Amendment A2: item 2 settings (registered before the run, this commit).**
  - S and S4 run on runners: `.github/workflows/e12v6.yml`, triggered by
    `experiments/infinity/e12v6/RUN_REQUEST`.
  - The inputs, bundle and seeds are E12's. Only the default-order scenario is generated
    (`t25_gen.js --only-model-order`; the seeds are unchanged by the flag).
  - The outputs are checked with `check_v6.py` (domain D4′, 3 GiB, at most 200 recorded misses
    per cell).
  - H runs on A's host on the same footing.
  - Primary measure: in-D4′ v6 misses in `all_model_order`, per cell, each root-caused.

- **Item 2, H: result** (A's host, 2026-12-07 07:07 UTC, code `7c20b4e`; `$SP/v6/H/res6_H.json`
  `eccd1c570920b86c…`, private).
  - E12's 128,500 harmless outputs were regenerated with the same inputs, bundle and seeds;
    the total equals run 4's.
  - Checked against v6, in-D4′:
    - default order (`all_model_order`): **0 of 20,500** outside v6, over_ii and exact;
    - single modifiers: **0 of 87,500**;
    - the alphabetical order (`all`): 1,971 of 20,500 outside v6. This is expected, because v6
      composes the other order; v4's default-order count on the same outputs was 1,771.
  - 0 failures. The harmless corpus conforms fully to v6 in the UI's default order.

- **Item 2, S and S4 on runners (A2): result** (run 47769202915, trigger `7a789a2`, 20 of 20
  shards succeeded; records on `results/t25` under `e12v6/run-47769202915-1/`).
  - 340,000 default-order outputs were checked against v6, with 0 failures. Of these, 249,720
    are in-D4′.
  - **Primary measure: 361 in-D4′ outputs lie outside v6 (0.14%), in two profiles only:**
    nslookup 248 of 4,220 and ipconfig 113 of 3,510. Every other profile: 0.
  - Every miss was root-caused from its recorded trace (all 361 recorded; stage-wise membership
    on the shortest of each).

    | Cause | Profile | Misses | Mechanism | Where v6 first rejects |
    |---|---|---|---|---|
    | **C1** | ipconfig p0 | 113 | Sed writes a supplementary-plane character (e.g. U+1D4CD); Sed sets content with `split("")`, i.e. as UTF-16 code units. ipconfig's CharacterInsertion has `Offset` 2, which `slice(0, Offset)` counts in code units, while the model counts code points. So the eligible positions start one character earlier than v6 allows (confirmed from `Sed.ts`, `CharacterInsertion.ts` and the profile; stage-wise membership). | CharacterInsertion |
    | **C2** | nslookup p0 | 248 | Shorthands (first in the default order) rewrites `-ixfrver=` to `-i=`. nslookup's CharacterInsertion has `Offset` 3, so this token is an option token, ending in a value character, of length at most Offset. That triggers the generator artefact the model already knows (`insertion_artefact`: `slice(0, Offset)` holds the whole token and `slice(lastChar)` appends its last character again). The model checks the artefact only on the input's tokens, not on tokens that an earlier stage creates (confirmed from `Shorthands.ts`, `CharacterInsertion.ts` and the profile). | CharacterInsertion |

    Neither can occur in the alphabetical order, where CharacterInsertion precedes Sed and
    Shorthands. That is consistent with E12 runs 3 and 4.
  - **Effect on verdicts: none.** Missed outputs can only invalidate ROBUST claims. On these two
    profiles the v3 records hold 2 EVADABLE units (ipconfig), 4 EVADABLE units (nslookup) and 1
    ROBUST unit (nslookup, `msra_process_injection`). That ROBUST unit is trivial: the rule's
    only command-line atom is `ParentCommandLine`, so it has no `CommandLine` atom.
  - **Effect on repairs.** Least repairs and hardened rules on ipconfig p0 and nslookup p0 are
    not shown sound for the default order until C1 and C2 are modelled. They are excluded from
    default-order repair claims, or covered by the fix below.
  - **T25 for the default order** therefore holds on D4′, as far as E12 samples it, on every
    profile except these two. This statement replaces the earlier goal of 0.
  - **Planned fix (v7; registered now, before any code).**
    - C1 and C2: CharacterInsertion's model is aligned with `CharacterInsertion.ts` for
      supplementary characters and for option tokens ending in a value character, once the
      mechanism is confirmed from the source (strings only).
    - Where exact alignment is not practical, the fix is a sound over-approximation. Acceptance: the 361 recorded misses are generated by v7,
      and v7 equals v6 on every other profile (programmatic check, as in V5 check 3).

- **A4: result** (A's host, 2026-12-07; `$SP/v6/redecide_robust_all.jsonl` `9211d05a813195a5…`, private).
  **All 43 re-decisions are ROBUST under v6 in the default order**: scope (i) 20 of 20
  trimmed and 17 of 17 all; scope (ii) 5 of 5 trimmed and 1 of 1 all. No timeout, error or
  EVADABLE. With E12-O, every non-trivial scope-(i) ROBUST unit is robust in the default
  order (25 of 25 trimmed), and 5 of them in every order. 13 scope-(i) decisions and 1
  scope-(ii) decision are on profiles where v7 differs from v6 (A5, below), and those are
  confirmed under v7.

- **Model v7 and amendment A5 (registered 2026-12-07, this commit, before the v7 re-decisions).**
  - `model_v4/model_v7.py` is v6 with CharacterInsertion made sound when other modifiers run
    before it. The two changes are below. Frozen code is not edited; `_build_transducers` is
    wrapped.
    - *C1:* if an earlier enabled modifier's parameters contain a supplementary-plane character,
      the insertion stage uses Offset 0. This is a superset of every Offset.
    - *C2:* if any modifier precedes the insertion stage and Offset > 0, the stage is the union
      of v6's stage and the artefact map t ↦ t·t[−1]. The map covers option tokens that end in a
      value character and have length at most Offset. Tokens of the types the modifier does not
      edit get identity ∪ artefact.
  - *Acceptance, checked before this registration was written:*
    - **361 of 361** recorded in-D4′ e12v6 misses are generated by v7.
    - v7 ⊇ v6 by construction (a union, and a smaller Offset), so every e12v6 and H output
      inside v6 is inside v7. **T25 for the default order therefore holds on D4′ for v7, as far
      as E12 samples it (0 misses).**
    - v7 differs from v6 only on profiles where CharacterInsertion has Offset > 0 and is not
      the first enabled modifier: 13 tools (arp, cacls, certutil, cmdkey, expand, ipconfig,
      netstat, nslookup, ping, regedit, regsvr32, rpcping, runas). In the alphabetical order
      CharacterInsertion is always first, so no v3, v4 or v5 result is affected.
    - The 5 every-order units (E12-O) have profiles without CharacterInsertion and are not
      affected.
  - *A5 re-decisions.* The default-order ROBUST decisions of A4 on the 13 tools are re-decided
    under v7: 13 scope-(i) decisions (certutil, netstat, ping, regsvr32) and 1 scope-(ii)
    decision (ping). Settings: `exp_redecide_v7.py`, the same as A4. The v7 verdict replaces the
    v6 verdict for the default-order claim. EVADABLE verdicts need no re-decision, because v7 ⊇
    v6 cannot remove an evasion.

- **A5: result** (A's host, 2026-12-07; `$SP/v6/v7_robust_all.jsonl` `c6fe13c73eb4477c…`, private). **14 of 14
  ROBUST under v7**: 13 scope-(i) decisions (6 trimmed, 7 all) and 1 scope-(ii) decision. So
  every non-trivial scope-(i) ROBUST unit (25 of 25 trimmed, 22 of 22 all) and every
  scope-(ii) E12-O unit (6 of 6) is robust in the UI's default order, under the model that
  conforms to the generator in that order (v7, 0 misses on E12's samples). 5 trimmed units are
  robust in every order (E12-O).

- **Item 3, witness replay (A1): result** (A's host, 2026-12-07 07:07 UTC; `$SP/v6/witness_replay.jsonl`
  `48c9f745682b105e…`, private). Of E0's 931 recorded EVADABLE witnesses:

  | Domain | DEFAULT_ORDER | NOT_IN_DEFAULT_ORDER | OUT_OF_DOMAIN (D4′) | SHIFTY | ERROR |
  |---|---|---|---|---|---|
  | trimmed (457) | **412** | 14 | 27 | 4 | 0 |
  | all (474) | **433** | 14 | 23 | 4 | 0 |

  - **412 of 457 trimmed evasions (90.2%) are evasions in the UI's default order as they
    stand.**
  - The 14 that are not are in reg (13) and msiexec (1); their witnesses depend on the
    alphabetical order.
- **Amendment A3 (registered before the re-decision runs, this commit).** The 86 non-replayed
  decisions (45 trimmed, 41 all) are re-decided under v6 on A's host rather than on runners,
  because the set is small and the pool is busy. Settings: `exp_redecide_v6.py`, scope (i)
  as E0, 900 s, 3 GiB, one process. A v6 EVADABLE on a shifty profile counts only if v4's
  exact semantics in the profile-file order also generates the witness; otherwise it is
  reported as UNCONFIRMED.

- **Item 3, re-decision (A3): result** (A's host, 2026-12-07 08:58 UTC, code `f91b753` + `a3_confirm_shifty.py`;
  `$SP/v6/redecide_all.jsonl` `4d0e02b7f89d5130…`, private). Note: the container restarted at
  08:25 UTC with 72 of 86 records written; the 14 missing units were run afterwards with the same
  settings (no record was rerun or replaced). The 86 decisions, v6 (profile-file order), scope (i), D4′:

  | Domain | Replay outcome | EVADABLE | ROBUST in D4′ | A3 UNCONFIRMED | UNDETERMINED | ERROR |
  |---|---|---|---|---|---|---|
  | trimmed (45) | NOT_IN_DEFAULT_ORDER 14 | 14 | | | | |
  | | OUT_OF_DOMAIN 27 | 17 | 6 | | 2 | 2 |
  | | SHIFTY 4 | 3 (A3 confirmed) | | 1 | | |
  | all (41) | NOT_IN_DEFAULT_ORDER 14 | 14 | | | | |
  | | OUT_OF_DOMAIN 23 | 13 | 6 | | 2 | 2 |
  | | SHIFTY 4 | 3 (A3 confirmed) | | 1 | | |

  - **Default-order EVADABLE in total: 446 of 457 trimmed (412 replayed + 34 re-decided) and
    463 of 474 all.** Every NOT_IN_DEFAULT_ORDER unit (reg, msiexec) is evadable in the default
    order too, with another witness.
  - The 11 trimmed units without a default-order evasion:
    - 6 are ROBUST in D4′ under the default order (cscript, net, query, schtasks, whoami,
      wscript). Their recorded evasions need an original outside D4′. They are evadable in the
      alphabetical order (E13), not shown evadable in the default order; no default-order claim
      is made outside D4′.
    - 1 is A3 UNCONFIRMED (expand p1): the v6 witness uses SHIFT's free content.
    - 2 are UNDETERMINED (wevtutil, nslookup: spurious counterexamples from the typing
      over-approximation, as in E0).
    - 2 are ERROR (schtasks, two rules): "a word-level stage must be the last one". In the
      profile-file order a word-level stage is not last, which the frozen global model does not
      support. Not decided; reported as a limitation of v6, not as a verdict.
  - The same 11 occur in the all domain.

- **What does not change.**
  - The 28 G4-X cross-witness decisions and the 152 confirmations are under the alphabetical
    order and stay valid for an attacker who reorders.
  - D's outcomes are under the default order, so they become the default-order comparison.

## E14: the cost of deployability, hardened rule against least repair (elevation item X3; registered 2026-12-07 05:50 UTC, commit 726909e, before E2-v4 run 2's records or E6-A1's ρ results are read)

- **Question.** Where the hardened rule H contains the least repair ρ (H4), how much does H
  over-match beyond ρ, and does that excess show up on real benign data? A reviewer can object
  that "contains the least repair" also holds for a useless rule, such as one matching
  everything. E14 measures the gap.
- **Population.** The verified groups of REPAIRED units in the E2-v4 census (model v4, scope
  (ii), D4), as `e2v4_actions/analyse.py` classifies them, with `hardened_contains_least` true.
  - The units of the four R-v4-1 profiles are reported apart (L32, V5).
  - Groups whose hardened rule did not compile are counted, not dropped.
  - If E2-v4 run 2 leaves units NOT_RUN, the population is the certified groups, and the
    censoring profile of `analyse.py` applies.
- **Measures (primary).** No new computation; all from the census records:
  1. `hardened_equals_least`: the share of groups where H is exactly ρ (zero cost).
  2. For the others, the length of the recorded avoidable-expansion word (a word in H ∖ ρ found
     by the inclusion check). It is reported as a distribution, with an upper bound on the
     shortest such word. The inclusion search is breadth-first over the class automaton, so
     the recorded word is a shortest one at class level. The paper reports it as "a word of
     length k exists", not as an exact minimum over characters.
  3. A manual classification of every recorded avoidable-expansion example by its mechanism:
     - case variants beyond ρ;
     - characters H admits but the attacker cannot produce at that position;
     - prefix or suffix freedom;
     - other.
     The rule names stay private (R39); only counts per mechanism are published.
- **Measure (primary, from E6-A1, reporting only).** On DARPA OpTC benign events, the false
  positives of H against those of ρ, per rule, on the groups of the population. These are the
  same numbers E6-A1 produces; E14 only pairs them. A false positive of H that ρ does not raise
  is the measured operational cost of deployability. Where E6-A1 does not evaluate ρ, the cost is
  reported as not measured.
  - *Caveat, registered now.* E6-A1's ρ comes from the v3 least repairs (E2, v3). The pairing
    is reported on the v3 groups, labelled as v3, until a v4 ρ is saved.
- **Measure (secondary, only if runner time allows after E15).** Class-weighted counting of H ∖ ρ
  by length (n = 16, 32, 64, 128 BMP characters), as the ratio |H ∖ ρ|ₙ / |H|ₙ. ρ is rebuilt
  with the census code (deterministic; already certified in E2-v4), H and ρ are determinised
  lazily, 600 s per group, and a time-out is recorded as such. If it is not run, it is reported
  as not measured.
- **Reading.** H4 counts as a meaningful detection-preservation result only together with
  these measures. A large gap, in density or in false positives, narrows the practical claim
  to "certified robust and deployable, at the measured cost". It does not remove it.
- **Owner.** A until handover, then C. Analysis code is written before the records are read.

**E14 result (A, 2026-12-07 21:45 UTC; `experiments/infinity/e14_analyse.py`).**
- *Disclosure.* The analysis code was written after the E2-v4 A2 records had been read for
  A2's own measures, not before as registered. E14 adds no selection: its population and
  measures are those registered, computed over all records.
- *Population.* The VERIFIED groups of the A2 records with `hardened_contains_least` true: 161
  groups. None is on an R-v4-1 profile.
- *Measure 1.* H = ρ in **57 of 161 groups (35.4%)**: zero cost there.
- *Measure 2.* The other 104 groups each have a recorded word in H ∖ ρ, a shortest one at class
  level, rendered with representative characters.
  - Length: minimum 2, median 11, maximum 49.
  - Histogram: 12 of length 1–4, 29 of 5–8, 39 of 9–16, 14 of 17–32, 10 longer than 32.
- *Measure 3 (classification by A, rule-based; examples private).*
  - Every one of the 104 words starts with the whitespace class, followed by text from the
    rule. So H fixes nothing before the matched text.
  - The rest of each word decides the classification. Because the word is a shortest one, the
    character that puts it outside ρ is needed for that.
  - 51 contain NUL and 15 a Unicode lookalike: characters H admits but the attacker cannot
    produce at that position (66).
  - 38 are printable ASCII. Their mechanism (most likely prefix or position freedom) cannot be
    read from the word alone; they are counted as *other, not attributed*.
  - 0 are attributed to case variants: the classes merge case, so a case variant cannot be
    seen at class level.
- *OpTC pairing* (v3 groups, labelled v3: E2 v3 least repairs, E6-A1).
  - On the 97 (rule, tool) pairs with both H and ρ evaluated, H raises **0** false-positive
    events that ρ does not raise, and ρ raises 0 that H does not. H has a false positive on 3
    of the pairs, all shared with ρ and with the original rule.
  - The cost is not measured for the 177 H units without a ρ.
- *Reading.*
  - Language level: H is strictly larger than ρ in two thirds of the groups, by short words
    built from characters a command line does not carry (NUL) or the attacker cannot place
    there.
  - Benign enterprise data: that excess cost no false positive.
  - So "contains the least repair" is not vacuous. H's excess over ρ is measurable at the
    language level and was not observed in deployment data. The claim stays "certified robust
    and deployable at the measured cost", with OpTC's limits (L27).
- *Correction to the Reading (C, 2026-12-08 03:51 UTC; the text above is left as written).*
  - "Certified robust" is wrong for H. OMEGA's P3 for H is a decision of the procedure, not a
    checked certificate, and the containment H ⊇ ρ is the producer's automaton inclusion. The
    certified objects are the least repairs ρ. The reading should be "robust by decision
    (P3) and deployable at the measured cost", with OpTC's limits (L27).
  - Measure 2 shows that the gap exists, not how large it is; the secondary density measure
    was not run. Measure 3 is a single-coder classification. The OpTC zero does not
    distinguish an excess that never matched from one that no benign event exercised, because
    exposure per command-line test was not counted. The manuscript (§8.4) states all three.

## V5: closing the residual model defect R-v4-1 (elevation item X2; registered 2026-12-07 05:24 UTC, commit bfb26d5, before any v5 code or run)

- **Problem (L32).** On profiles whose Sed replacements contain a character with a
  multi-character JavaScript upper case (ŉ, U+0149; profiles makecab, adfind, extrac32,
  expand p1), Sed computes later match indices in the upper-cased token. Those indices are
  misaligned with the original, so the real generator produces outputs outside τ⁺(v4). E12 runs
  3 and 4 observed them (makecab only).
- **Model v5 = v4 plus one sound over-approximation stage.**
  - On every profile whose Sed statements can emit an expanding character (detected from the
    statements, not from a hard-coded list), a token-level stage follows the Sed entry.
  - The stage copies the token until Sed has emitted an expanding character. From there to the
    end of the token, any content may be replaced, deleted or inserted.
  - Index misalignment only moves later Sed matches to positions after the expanding character.
    Upper-case indices before it coincide with the original's. So every real output lies in the
    v5 image (argument written out in `model_v5.py`), and v5 ⊇ v4.
  - It is implemented as a wrapper of `ToolProfile.transducers`, which both the decision chain
    and the per-command semantics use. Frozen code is not edited.
- **Checks (all registered here, before the code exists).**
  1. *Recorded misses.* Every in-D4 v4 miss recorded in E12 runs 3 and 4 on these profiles must be
     generated by v5 from its original. Any exception means the stage is wrong; it is fixed and
     reported.
  2. *Full re-check.* E12's generator outputs for every input of the affected tools in sets S
     and S4 are regenerated: same inputs, bundle and seeds (seeds depend only on the input id,
     so filtering by tool reproduces E12's outputs exactly). They are checked against v5, on
     GitHub runners. Primary measure: in-D4 v5 misses in the in-scope scenarios (`all` and
     single modifiers). T25 for v5 on D4 holds, as far as E12 samples it, iff this is 0.
     `all_model_order` stays out of scope (L30).
  3. *Unaffected profiles.* v5's transducers equal v4's on every other profile (checked
     programmatically for all Windows profiles), so E12's v4 results carry over to them.
  4. *Verdicts.* The 5 v3 units on these profiles are re-decided under v5, scope (ii), D4. The
     expectation: the 4 EVADABLE stay EVADABLE (an over-approximation cannot remove an evasion);
     the trivial ROBUST unit stays ROBUST (no CommandLine atom).
- **Effect on claims.** If check 2 gives 0, L32 is closed for T25 on D4, as far as E12 samples
  it. Least repairs on the four profiles are then least *for v5*, sound for the generator but
  possibly not minimal for it; the paper says so.
- **Host.** Code and checks 1, 3 and 4 on A's host; check 2 on runners. Records private.

**V5 checks 1, 3 and 4: results** (A's host, 2026-12-07 05:40–05:58 UTC, code `b63d83d`; records
`$SP/v5/`, private). Check 4 first ran against the wrong SigmaHQ checkout (`552f3fee`). The
rerun at the pin `9688134` gives identical outcomes and is the result.
- *Check 1 (recorded misses).* An earlier pass over the raw results of runs 3 and 4 found 19
  in-scope in-D4 v4 misses, all generated by v5. That pass was not committed. The committed
  `v5_recheck_misses.py` then rechecked run 4's 19 misses: the 17 recorded ones and the 2
  regenerated ones. All 19 lie in v5 (over_ii, over_i, and v5's per-command semantics); v4
  generates none of them. Run 3's outputs are seed-identical to run 4's, and its totals are
  equal, so its misses are the same outputs.
- *Check 3 (unaffected profiles).* Of the 71 Windows profiles with a modelled modifier, exactly
  the four registered ones get the stage: makecab 0, adfind 0, extrac32 0 and expand 1. On the
  other 67, v5's stages equal v4's; `closure5` returns `closure4` by construction. E12's v4
  results therefore carry over to v5 on those 67.
- *Check 4 (verdicts; scope (ii), D4, 900 s).* The 5 units on these profiles:
  - **4 EVADABLE.** These are expand p1 (cabinet expansion), extrac32 0, and adfind 0 (renamed
    AdFind; webshell patterns).
    - For extrac32 and both adfind units, v5's own witness is also generated by v4's exact
      semantics.
    - For expand p1, v5's witness uses the stage's over-approximation, and v4 does not generate
      it. That unit's verdict rests on its v4 witness, which V4-R replayed as CONFIRMED (both
      domains). All four v4 witnesses are CONFIRMED in V4-R. Since v5 ⊇ v4, they are v5 outputs
      too.
  - **1 ROBUST.** PUA AdFind on adfind 0: the rule has no CommandLine atom.
  - The expectation is met: no verdict changes.

**V5 amendment A2: domain D4′ = D4 ∖ {ẞ}** (registered 2026-12-07 06:08 UTC, commit 17b1d3f, found by A's audit while writing v6; no result depends on it yet).
- **Gap.** ẞ (U+1E9E) is in D4, because its upper case is itself. RandomCase can lower-case
  it to ß, whose upper case "SS" expands. RandomCase precedes Sed in both the alphabetical
  and the usual profile orders, so a later Sed on that token could misalign, as in R-v4-1.
  It is the only such character: the JavaScript tables give exactly one D4 character whose
  lower case has an expanding upper case.
- **Evidence it was never exercised.** E12's inputs (H, S and S4) contain no ẞ. ẞ occurs in
  profile parameters only in the insertion tables of expand, nslookup and rpcping. Of those,
  only expand p1 also uses Sed, and v5's stage already covers it: ß is an expanding
  character.
- **Fix.** v5 and v6 use the domain D4′ = D4 ∖ {ẞ} for input commands.
  - Robust verdicts over D4 imply robust verdicts over D4′, so no ROBUST claim changes.
  - No recorded EVADABLE original or witness contains ẞ: 0 of 931 in E0's v3 records
    (`out/v3/universal/universal_records.jsonl`, `a2c61b3a…`; 457 trimmed and 474 all). A first
    count on an older record file (`univ_all`) was replaced by this one before the text was used,
    so no EVADABLE claim changes.
  - The papers' domain statement adds ẞ to the excluded characters.

**V5 amendment A1 (registered before check 2 runs; time = this commit's time).**
- *Implementation, disclosed against the registration.*
  - v5 adds its stage to the model's stage list (`GlobalModelV5`, after the last Sed stage) and
    applies the same stage in the per-command semantics (`closure5`). It does not wrap
    `ToolProfile.transducers`. The decision chain and the per-command semantics still both use
    it. Frozen code is not edited.
  - The trigger is wider than registered: a profile gets the stage if Sed is used and *any* used
    modifier's parameters contain an expanding character, not only Sed's. That over-approximates
    more, never less. Check 3 shows the trigger selects exactly the four registered profiles.
  - The stage copies the token up to its first expanding character, whatever produced it
    (CharacterInsertion can, before Sed, on expand p1). It replaces that character and the rest
    by any content.
  - On these four profiles the per-command semantics `closure5` is an over-approximation, so it
    no longer confirms witnesses there. An EVADABLE verdict on these profiles counts only if
    its witness is also generated by v4's exact semantics; check 4 records this.
- *Check 2 host.* Check 2 runs on A's host, not on runners. The runner pool is occupied:
  E2-v4 run 2 and E12-O A1 are running, and E15 is queued for about 5.5 hours. Everything else
  is unchanged.
  - Inputs: E12's S and S4 for makecab, adfind, extrac32 and expand (250 inputs each per set).
    They are filtered from E12's input files, which were regenerated locally with the
    registered command. The concatenation of H, S and S4 hashes to E12's recorded
    `3828ba95…e6c3`.
  - Bundle: E12's bundle (`f307b855…5e56`, ArgFuscator `aeca415`).
  - Generation: `t25_gen.js --n 10 --trace` without sharding. Seeds depend only on the salt,
    the input id, the scenario and the index, so this reproduces E12's outputs for these inputs.
  - Membership: `model_v4/check_v5.py`, the check_membership interface, 3 GiB, per-cell miss
    recording raised to 2,000 so that every in-scope in-D4 miss is recorded.
  - *Reproduction checks*, run before the v5 result is read:
    1. the output count per (tool, scenario) equals E12 run 4's count on the same cells,
       allowing for the missing sub-shard 32 of S4 and the v4-unchecked sub-shard 32 of S;
    2. every one of run 4's 19 recorded or regenerated in-scope in-D4 v4 misses appears among
       the regenerated outputs.
- *Checks 1 and 3, already run* (A's host, before check 2), reported in the result.
- *Restart, 07:06 UTC (commit 7c20b4e).* The first check-2 pass (started 05:47) recomputed v5's per-command
  semantics for every output. It was stopped before writing any result and restarted with a
  memo of `closure5` per (profile, command, enabled modifiers, order), a pure function, so the
  results are unchanged and only the speed differs. The v4 recount in the same script was
  dropped for host load; it was not one of the reproduction checks above, which had already
  passed. The F-ORD v6 check on H was restarted the same way.

**V5 check 2: result** (A's host, finished 2026-12-07 10:00 UTC; code `7c20b4e`; records private:
`v5/check2/res5_S.json` `d810a8d095da94f6…`, `res5_S4.json` `b764740d91e71f9e…`).
- *Restart disclosure.* The container restarted at 08:25 UTC during the membership step. No
  result had been written. The generated outputs were kept; `sha256sum -c` against the
  `sha256.txt` recorded at generation (07:08) passed for every file before the step was rerun,
  unchanged, from the start.
- 140,000 outputs (70,000 per set), 0 failures. Domain D4′ (amendment A2).
- **Primary measure: in-D4′ v5 misses in the in-scope scenarios (`all` and single modifiers):
  0 in S (of 28,670 in-D4′ in-scope outputs) and 0 in S4 (of 60,000).** Under v4, run 4 had
  19 such misses on these cells (makecab).
- All misses are in `all_model_order`, the out-of-scope scenario (L30, F-ORD): S 250 of 4,790
  (adfind 13, expand 73, extrac32 69, makecab 95); S4 713 of 10,000 (31, 242, 212, 228). This is
  expected, because v5 composes the stages alphabetically; v6 and e12v6 cover the default order.
- **Consequence.** As registered, L32 is closed for T25 on D4′, as far as E12 samples it. Least
  repairs on the four profiles are least *for v5*: sound for the generator, possibly not
  minimal for it.

## Amendments by the coordinator to C's registrations R-C-4 and R-C-5 (registered 2026-12-07 01:17 UTC, before the runs they change)

The registrations themselves are in `coordination/C/REGISTRATIONS.md` on C's branch.

**R-C-5 amendment A1 (E0-R): host.**
- E0-R runs on 20 GitHub-hosted `ubuntu-latest` runners instead of C's host:
  `.github/workflows/e0r.yml`, `experiments/infinity/e0r_actions/run_shard.sh`.
- **Unchanged.** The command (`exp_universal.py --modifiers all --timeout 240`, no
  `--benign`), 3 workers per runner (R-C-5's `--jobs 3`), SigmaHQ `552f3fee420e`, ArgFuscator
  `aeca415`, the frozen `src/` and `experiments/robustness/`, the strata, measures and
  analysis.
- **Sharding.** The release's rule files, sorted, are split by index mod 20. Pairs are chosen
  per rule file, so the shards partition E0's pairs. The union must give the 760 pairs of
  R-C-5; any shortfall is reported.
- **Records.** Encrypted on the runner, as in E6-A2.
- **Effect.** Stratum (a) now checks reproduction across A's host and a GitHub runner, instead
  of A's host and C's host. Differences involving TIMEOUT or ERROR are reported separately, as
  R-C-5 already says.
- **Why.** About 1 h instead of about 8 h, and C's cores go to WS-C5, E2-ext and E2-R. C does
  not run E0-R locally.

**E0-R result (R-C-5 with A1; recorded 2026-12-07 by A, the coordinator).**
- **Run.** Workflow `e0r.yml`, trigger `1d23c49`, run 47728332596, 20/20 shards completed,
  0 traceback lines. Every shard reports code `1d23c4972d15`, an empty diff of `src/` and
  `experiments/robustness/` against `ca9d24a`, and SigmaHQ `552f3fee420e`. Each shard's record
  file matches the SHA-256 and the record count in its `env.txt`.
- **Records.** 760 pairs, the 760 of R-C-5 (no shortfall). Merged file (private) SHA-256
  `eee6ba5ca168aa0b13dd388e13d8f71b51d073bb7860f7b5c5c768d8c683014d`.
- **Analysis.** C's `e0r_strata.py compare` (705fce1, registered with R-C-5), release records
  against the v3 records (`a2c61b3a…`). The file strata reproduce R-C-5's table: 1,143 / 39 / 11
  files.
- **(a) Reproduction, identical detection (752 units per domain).**

  | Domain | Decided in both, same verdict | Decided in both, different | Involve TIMEOUT or ERROR |
  |---|---|---|---|
  | trimmed | 714 | **0** | 38 (21 TIMEOUT→TIMEOUT, 10 ERROR→ERROR, 4 UNDETERMINED→TIMEOUT, 2 TIMEOUT→EVADABLE, 1 EVADABLE→TIMEOUT) |
  | all | 716 | **0** | 36 (17 TIMEOUT→TIMEOUT, 10 ERROR→ERROR, 3 UNDETERMINED→TIMEOUT, 2 TIMEOUT→EVADABLE, 1 EVADABLE→TIMEOUT, 1 ROBUST→TIMEOUT, 1 TIMEOUT→ROBUST, 1 TIMEOUT→UNDETERMINED) |

  0 determinism failures: every unit decided on both hosts (A's host for v3, a GitHub runner
  for the release) has the same verdict. The 36–38 units with TIMEOUT or ERROR depend on budget
  and load; they are neither failures nor successes.
- **(b) Detection changed (39 files).** Among units decided in both snapshots, **no verdict
  changed**: every transition is X→X (for example 16 ROBUST→ROBUST and 16 or 13 EVADABLE→EVADABLE
  with image fields changed only). The other entries are 1 EVADABLE→TIMEOUT (CommandLine and
  condition changed) and 2 units that exist only in `9688134` (a new rule–profile pairing:
  1 EVADABLE, 1 UNDETERMINED).
- **(c) Only in `9688134`.** 6 pairs; all their units are EVADABLE in both domains.
- **Against the expectation.** (a) reproduced exactly, as expected. (b): the expectation of a
  few verdict changes concentrated in CommandLine edits was not borne out; there are none
  among decided units.
- **What the paper may say.** "Across two SigmaHQ snapshots about five months apart, every
  verdict decided in both is the same, on two different hosts (counts on a census; no
  interval)." Not "temporal generalisation". The result is a v3 result.

**R-C-4 amendment A2 (E2-R): second host.**
- E2-R runs on C's host and on B's host.
  - **Split.** C runs the units with even parity, B those with odd parity. The parity is
    int(SHA-256("E2-ext/part/v1/" + json.dumps(key)), 16) mod 2, the same salt-fixed split
    as E2-ext. Each host runs its half in ascending R-C-4 rank.
  - **Settings.** C's wrapper and E2's registered settings, unchanged. `--jobs 1` on C, beside
    E2-ext. Up to `--jobs 2` on B once B1 and B2 have finished. Same stop time (2026-12-11
    06:00 UTC).
- **Primary sample.**
  - u\* is the smallest R-C-4 rank among population units started on neither host. The
    primary sample is every unit with rank below u\*.
  - The rank is a hash of the key, and the parity uses an independent salt, so this is still a
    uniform sample of the population.
  - Units with rank at or above u\* are reported separately.
- **Reporting.** Outcomes per host and pooled. The host is recorded with every record, as
  before.
- **Start.** C may start now on its idle core (answer to C's decision 3). B starts after B1/B2.
- **Sub-split on B (added 2026-12-07 01:31 UTC, before B starts; answer to B's question).** C's wrapper runs
  one unit at a time. B may therefore run two processes on part 1:
  - B-a takes the part-1 units with int(SHA-256("E2-R/sub/v1/" + json.dumps(key)), 16) even,
    B-b those with it odd. Each process runs in ascending rank. The salt is new and fixed now.
  - The primary-sample rule is unchanged: u\* is the smallest rank among population units
    started by no process on either host. So the sample stays uniform.
  - Each record notes its process (B-a or B-b).

**R-C-4 amendment A3 (E2-R): A's host takes the top of part 0** (registered 2026-12-08, before
any unit of the top range has started on any host; time is the commit's).
- *Why.* At 01:41 UTC C had 132 of part 0's 247 units recorded, contiguous in part-0 order, at
  about 6 units an hour (37 in the last 6 h). The rest would need about 19 h. B's part 1 is
  final, and the author asked for the work to finish sooner without compromise.
- *Split, fixed now.* Units of part 0 at part-0 position (ascending rank among part-0 units,
  0-based) **192 and above** (55 units) run on A's host; C runs positions below 192 and stops
  there.
  - A runs 2 processes, the same count as B on the same machine type. Process J of 2 takes
    the positions with (position − 192) mod 2 = J, in ascending order. A starts when E7 has
    finished on its host, so that no other experiment shares the cores.
- *Code.* `e2r_a_share.py` calls C's wrapper `exp_certify_e2r.py`, copied byte for byte from
  C's branch (with `exp_certify_ext.py`), with the same population file (`019fee82ba93…`), stop
  time and arguments. It changes only which units the wrapper treats as part 0 in that process.
  Each record's `e2r.part` stays its true parity, 0.
- *Fingerprint.* `certify.py` and `exp_certify.py` on A's branch differ from C's by the removal
  of two unused imports (`CharSet`, `matcher`; lint commit, no other change, used by no wrapper).
  So the records' `code_fingerprint` differs for those two files. Behaviour is identical.
- *Host.* Records carry A's host. Outcomes are reported per host (C, B, A) and pooled, as in A2.
  The budget is wall-clock (900 s, 5 GiB) on comparable 4-core hosts.
- *Duplicates.* If a unit at position ≥ 192 is also run by C, C's record is primary. A's
  record is reported as a duplicate and excluded from the counts, and the pair is compared.
- *Sample.* With every part-0 and part-1 unit run, E2-R is a census of the 476 units (R-C-4
  stop rule).

**R-C-4 amendment A4 (E2-R): B's idle host takes part of A3's range** (registered 2026-12-08,
before any unit at part-0 position 192 or above has started on any host; time is the commit's).
- *Why.* B's host has been idle since its part 1 finished (00:26 UTC). A's host cannot start A3
  before E7 finishes (about 07:00–08:00 UTC). Moving most of A3's range to B shortens the census
  without changing any unit's treatment.
- *Split, fixed now.* Positions 192–231 (40 units) run on **B**, positions 232–246 (15 units) on
  **A**. C's range (below 192) is unchanged.
  - Each host runs 2 processes. Process J of 2 takes the positions with
    (position − LO) mod 2 = J in its range LO–HI, in ascending order (B: 20 and 20 units; A: 8
    and 7). B starts when the author relays this; A starts when E7 has exited, as in A3.
- *Code.* `e2r_a_share.py` gains an optional `E2R_RANGE="LO-HI"`; without it the A3 behaviour is
  unchanged. Everything else is C's wrapper with the same population (`019fee82…`), stop time
  (2026-12-11 06:00 UTC), budget and arguments. Records carry the host; outcomes are reported per
  host (C, B, A) and pooled.
- *Fallback, fixed now.* If B has not started by the time A's 15 units are recorded, A runs B's
  range itself (same command with `E2R_RANGE=192-231`), and B is told not to start. Should a
  unit still be recorded on two hosts, the record of the host it was assigned to here is primary
  (C below 192, B for 192–231, A for 232–246); the other is reported as a duplicate, excluded
  from the counts, and the pair is compared. This rule does not depend on any outcome.

**Censoring and estimands for E2-R and E2-ext (analysis clarification, registered 2026-12-07 01:39 UTC,
before any E2-R or E2-ext outcome has been tabulated).** Random ordering makes the *attempted*
units a uniform sample. It does not make the *completed* units representative, because
difficulty varies. So:
- **Estimand.** E2-R's primary share is the share of attempted units whose every group is
  VERIFIED least *within the registered budget* (900 s, 5 GiB). Time-outs, `MemoryError`,
  worker deaths and `CHECKER_ERROR` stay in the denominator as not certified. The estimand is
  not "a least repair exists" and is never reported as such.
- **Bounds.** Next to the 95% Clopper–Pearson interval for the primary share, report the
  share that certification could still reach: (certified + resource-limited) / attempted. The
  existence share at an unlimited budget lies in that range, up to INFEASIBLE groups.
- **Censoring profile.** For completed against resource-limited units, report the distributions
  of tool, number of applicable modifiers, rule size (selection count, regex bytes) and v3
  decision time. The comparison is descriptive; no test result is used to choose the analysis.
- **Unfinished at the stop time.** Units running at 2026-12-11 06:00 UTC are censored at
  their elapsed time and reported as a separate row. They are excluded from the u\* prefix only
  if they started after the last completed rank, as the registered rule already says.
- **E2-ext** is reported as a step survival curve: the share still undecided at 900 s (all, by
  construction) and at 1,800 s, over S. A "decided share among units that finished" is never
  reported alone.
- **Clustering.** Groups within units and units within rules: rule-level counts are given
  beside unit-level shares, as R-C-4 already requires.

## V4-C: certificates under model v4, scope (ii) (registered 2026-12-06 20:07 UTC, commit 4ed5e51, before the full run; heading time corrected)

- **Why.** It closes L31: V4-R's agreement is a decision, not a certificate.
- **Driver.** `experiments/infinity/model_v4/exp_certify_v4.py`. It is E1-ii's wrapper with the v4
  chain:
  - a D4 restriction after BMP, and the respacing SFT before Erase;
  - the exact re-check of counterexamples uses v4's semantics.
  The certificate format and the Coq-extracted checker are unchanged. A respacing stage is an
  ordinary character-level SFT, so the checker verifies it like every other stage.
- **Units.** All 257 scope-(i) ROBUST units of v3 E0 (trimmed), as in E1-ii. The 20 units that
  E10 and V4-R found evadable under scope (ii) are expected to give EVADABLE_CONFIRMED.
- **Budget.** 900 s and 5 GiB per unit, jobs 1, low priority. PCC 1 (class level).
- **Prediction.** 237 CERTIFIED, matching V4-R and E1-ii. Any other outcome on a V4-R
  STILL_ROBUST unit is examined.
- **Smoke test (not in any denominator).** 12 units of 4 rules: 6 CERTIFIED (the 5 non-trivial
  scope-(ii) ROBUST units and one trivial unit) and 6 EVADABLE_CONFIRMED (E10 flips). This
  matches V4-R exactly.

**V4-C result** (2026-12-06 20:08–21:25 UTC, code `4ed5e516dc72`; records private, SHA-256 prefix
`2df684b7350964aa`).
- **237 of 257 CERTIFIED under the v4 chain**, which is every V4-R STILL_ROBUST unit (trimmed,
  scope (ii)). They hold 238 groups, each VERIFIED robust by the Coq-extracted checker.
- **19 EVADABLE_CONFIRMED.** These are exactly V4-R's flips with exact v4 counterexamples. E1-ii had
  18, with the powershell unit timing out at 900 s. Under v4 that unit is confirmed.
- **1 MemoryError**: the renamed-schtasks unit, UNDETERMINED in V4-R and E10, and over budget in
  E1-ii too.
- Wall-clock per unit: median 4.7 s, max 386 s.
- **Prediction met.** L31 is closed for scope (ii), trimmed domain, PCC 1, on D4. Character-level
  (PCC 2) v4 certificates and the all-domain run have not been made.

**V4-C amendment A1: PCC 2** (registered 2026-12-06 21:26 UTC, commit af21f22, before the run started at 21:26:11; heading time corrected).
- The same driver with `--chars`: the checker decides Proposition A's conditions and derives the
  class transducers itself, as in E1c.
- Same 257 units and the same budget.
- Prediction: the same 237 CERTIFIED, at about 3 times PCC 1's checking time.

**V4-C amendment A1 result** (PCC 2; 2026-12-06 21:26–22:42 UTC, code `af21f220a71a`; records
private, SHA-256 prefix `acc3fedfc1f2f1d0`).
- **237 CERTIFIED at character level**, the same units as PCC 1. All 238 groups were VERIFIED by
  the extracted checker, with Proposition A's conditions decided inside it.
- 19 EVADABLE_CONFIRMED and 1 MemoryError (renamed schtasks), as with PCC 1.
- Wall-clock per unit: median 5.5 s, max 328 s.
- Prediction met. L31 is closed for scope (ii), trimmed domain, PCC 1 and PCC 2, on D4.


## WS-D4: D's headline reproduction (recorded 2026-12-08 by the coordinator from D's report, `coordination/D/WS_D4_REPRODUCTION.md`, D's commit d3d2edd; aggregates only)

- *What D is.* A clean-room re-implementation, written separately and blind: its own
  generator model, Sigma matcher, decision procedure and an independently built certificate
  checker (from `pcc/driver.ml` and the Coq-extracted checker). RuleProof's model, producer and
  cohort code were not read. Not independent human peer review.
- *Population.* A 450-unit subset per domain (900 decisions): every ROBUST unit (257 trimmed, 254
  all), a 150-unit sample of the 457 trimmed EVADABLE units, 42 UNDETERMINED, 1 TIMEOUT, 0 ERROR.
- *Results.* 0 contradictions in 900 decisions (no unit ROBUST on one side and EVADABLE on the
  other). Of the 257 trimmed ROBUST units D proves 232 (the trivial ones, no `CommandLine` atom)
  and returns NO_EVASION_FOUND for the 25 non-trivial ones. 278 of 278 scope-(i) certificates
  VERIFIED by D's checker build. Of the 150 sampled EVADABLE units D confirms an evasion for 89;
  for the rest D found none within its budget. (D's prose gives 47 for that remainder; its
  cross-tabulation gives 61 = 150 − 89. The cross-tabulation is used.)
- *Boundaries, as D states them.* Non-trivial robustness rests on certificate re-checking plus
  non-refutation, not on an independent proof; D did not re-derive τ (L21); D decided scope (i)
  only, so the scope-(ii) survivors were not re-decided blind; ERROR and TIMEOUT dispositions
  were not exercised.
- *Traceability items D raised.* "406 rules" is the E0 cohort (this registry, E0 population).
  "5 units from 3 rules": the 237 trimmed STILL_ROBUST units of E10 include 5 whose rule has a
  `CommandLine` atom, from 3 rules (computed by the coordinator from E10's records; the
  all-domain count is 1 unit from 1 rule).

## E16: which evasions use a transformation Windows executed equivalently (E15 × E9; registered 2026-12-08 08:24 UTC, commit 2988d68, before any E16 code or computation)

- *Question.* EVADABLE verdicts are evasions of the generator, not tested attacks (L05, L25).
  For how many of the 457 trimmed EVADABLE units does the evasion need only a transformation
  that E9 saw Windows execute equivalently on the same tool?
- *Data, all existing; nothing is run.* E15's per-unit records (private evidence repository,
  `e15/e15_units.jsonl`: for each unit the single modifiers that alone make it EVADABLE) and
  E9 run 1's per-cell table (`winval/run-47665991878-1/analysis.json`, `per_tool_modifier`,
  strict output equivalence; run 2 is identical).
- *Measure.* For a unit with tool t and sufficient single modifiers S:
  - **(A) supported:** some m in S has an E9 cell (t, m) with every variant strictly
    equivalent;
  - **(B) untested:** S is non-empty but no m in S has an E9 cell (tool or cell not run);
  - **(C) only non-equivalent cells:** every m in S with an E9 cell has at least one
    non-equivalent variant, and at least one such cell exists;
  - **(D) combination needed:** S is empty; reported with the (t, all) cell's status.
  Units, and the rules they come from, are counted per category. Secondary, disclosed as
  post-hoc: (A) recounted with E9's ECHO_CASE/ECHO_PATH differences treated as equivalent.
- *Prediction.* A majority of the 457 units fall in (A).
- *Limits stated in advance.* E9 transformed harmless commands, not the witnesses, on one
  Windows Server 2025 image; a cell that is equivalent on a harmless argument is evidence, not
  proof, that the witness executes equivalently. Aggregates only (R39).

**E16: result** (computed 2026-12-08 after the registration above; `experiments/infinity/e16/e16_crossref.py`;
aggregates in `experiments/infinity/data/e16_summary.json`).
- Population 457 trimmed EVADABLE units from 306 rules.
- (A) supported: **322 units (236 rules)**. (B) untested: 81 (64 rules), all on tools E9 did
  not run: wscript 16, regsvr32 15, wmic 14 (absent from Windows Server 2025), msiexec 7, and
  16 other tools outside E9's 44. (C) only non-equivalent cells: 1. (D) combination needed:
  53, of which 43 have an all-modifier cell that was equivalent in every trial, 1 one that was
  not, and 9 are untested.
- So 365 of 457 evasions (79.9%) need only transformations that Windows executed equivalently
  on the same tool in every E9 trial, 2 need only transformations E9 found to change behaviour,
  and 90 are untested. The prediction (a majority in (A)) holds.
- Secondary (post-hoc echo classification): unchanged, because the two non-equivalent cells
  involved (reg with CharacterInsertion, extrac32 with QuoteInsertion) are behavioural.
- Limits as registered: harmless arguments, not the witnesses; one Server 2025 image.

## E17: E9 on a Windows client build, extended to the tools E9 did not cover (registered 2026-12-08, before any E17 run; to be run by the author on the author's own machine)

- *Why.* E9 ran on one Windows Server 2025 image (R08: "client Windows builds untested"), wmic
  was absent there, and E16 left 90 evasions on untested tools or cells.
- *Where.* An isolated, disposable Windows 10 or 11 client environment chosen by the author:
  Windows Sandbox, or a Windows 11 Enterprise Evaluation VM with no network adapter. Run by the
  author, following
  `experiments/infinity/windows_validation/LOCAL_RUN_E17.md`.
- *Part 1, replication (no new code).* The committed package, unchanged (variants SHA-256
  `8564f35d…` in LF form), run with `-IUnderstandIsolated`, all variants, 15 s per process; the
  (b), (b2), (c) and (c+) tests as in E9 run 2. wmic is run if the build provides it (as an
  optional feature it may need enabling; recorded either way). Reported exactly as E9, plus the
  list of (tool, modifier) cells whose strict-equivalence status differs from E9 run 1.
  *Prediction:* the cells that were non-equivalent on Server 2025 are non-equivalent on the
  client build and no other cell changes status, apart from echo-only differences.
- *Part 2, extension.* For each tool E16 counted as untested that has a console-only,
  non-interactive, offline, harmless invocation (candidates: robocopy /L, ipconfig, where,
  tar -t, nbtstat -n, takeown on a fixture file, at, rpcping to 127.0.0.1, vaultcmd /list,
  csc and msbuild on fixtures, aspnet_compiler, addinutil, winget --info), a harmless command is
  added to a new file `harmless_commands_e17.json` in E9's format, with its rationale, and
  committed **before** any of its variants is run on Windows. GUI-only tools (wscript,
  regsvr32, msiexec, cmstp), tools needing a domain or a download (adfind, procdump) and any tool
  without such an invocation are listed as excluded with the reason. Variants come from the same
  harness and ArgFuscator commit `aeca415`, seeded, 20 per (tool, scenario) as in E9, and are
  committed with their SHA-256 before the run.
- *Analysis.* `analyze.py` per cell, Clopper–Pearson 95% intervals; every non-equivalence
  reported with its category; failed steps reported as failed. E16 is then recomputed with E9 and
  E17 cells together and reported as **E16-R** beside E16, whose registered numbers stand.
- *Safety.* Harmless invocations only; no witness and no attack command is executed; no network;
  disposable environment. Raw outputs contain only harmless commands and go to the results
  branch `results/winval` under `winval/e17-<date>/`.
- *Limits stated in advance.* One client build; harmless arguments, not witnesses.

## PH-1: post-hoc descriptive counts for the article (registered 2026-12-08 by C, before computing; not pre-registered analyses)

- **Why.** Internal reviews asked for rule-level counts beside unit counts for the E2-v4 census
  (B's final review, row 2.8) and for the selection profile of the certified E2 subset.
- **Disclosure.** These are post hoc and descriptive; no test is computed. Before registering,
  C read only the outcome tally of the E2-v4 amendment A2 records (250 units: 230 with a
  verified least repair, 16 timeouts, 4 MemoryError), which the A2 result already reports.
- **(a) E2-v4 rule-level count.** Input: the A2 records in the private evidence repository
  (`scratch/e2v4_h4/least_{0,1}/least_records.jsonl`, origin/main), which hold the 250 REPAIRED
  units of run 2. Measure: the number of distinct rules among the 249 REPAIRED units of the
  claim set (the 4 R-v4-1 units excluded as registered). The 10 ALREADY_ROBUST units of run 2
  are not in these records; their rules are not counted, and this is stated wherever the count
  is used.
- **(b) Selection profile of the certified E2 (v3) subset.** B's `stats/SELECTION_BIAS_R33.md`
  (B's branch, merged E2 records `96834b86…`) is quoted, not recomputed.
- **Not done.** A time-to-certify distribution for the census would need the run-2 records, which
  are on A's host only; the A2 recomputation times are not a substitute and are not reported.

**PH-1 result** (computed 2026-12-08 after the registration above; inline script,
reading the A2 records with `git show`, nothing checked out; aggregates only).
- (a) The 250 A2 units (the REPAIRED units of run 2) come from 170 rules. Excluding the R-v4-1
  unit leaves the 249 REPAIRED units of the claim set, from **169 rules**. Units are keyed
  (rule, ?, tool, profile, domain); 20 records that carry only `key` (timeouts and MemoryError
  of the A2 recomputation) were included through their keys, since membership in the REPAIRED
  set comes from run 2, not from A2's outcome.
- (b) Quoted from B: the 159 certified E2 (v3) units have about a third of the CommandLine NFA
  states of the 298 resource-limited units (median 75 against 247.5), fewer modelled modifiers,
  no ReorderArgs unit, and no `powershell`, `schtasks` or `netsh` unit (134 of the 298
  resource-limited units are of these three tools).

## PH-1 amendment (A): census facts from the run-2 records (requested by C on 2026-12-08, `coordination/C/TO_A_2026-12-08.md`; computed by A on 2026-12-08; post hoc, descriptive, aggregates only)

- **Disclosure.** Post hoc and descriptive, like PH-1; no test is computed. A had read the run-2
  analysis (`analyse.py` output, registry "E2-v4 run 2 result") before C's request, but not these
  counts.
- **Input.** The decrypted run-2 shards (Actions run 47747307657, 20 shards), on A's host only.
  The rule set is SigmaHQ 9688134 `rules/windows/process_creation`.
- **Method.**
  - The plan and unit classes are built exactly as in `analyse.py`, using its own `unit_class`
    and `R_V4_1`, over the claim set (577 units).
  - Time to certify is the `seconds` field of each certified unit's record (wall time of the unit
    in its worker).
  - The "headline 5" are the E10 trimmed STILL_ROBUST units whose rule has a CommandLine atom
    (E10 records, `first_token_records.jsonl`): 5 units from 3 rules.
  - Script: inline; it imports `analyse.py` and `stratify_l29.has_cmdline_atom`
    unchanged.

**PH-1 amendment (A) result.**
- **(1) ALREADY_ROBUST units and the headline 5.**
  - 2 of the 10 ALREADY_ROBUST units are among the headline 5. Both come from 1 rule.
  - The other 3 headline units are RESOURCE_LIMITED, all 3 by timeout.
  - The other 8 ALREADY_ROBUST units come from 1 rule, which also has REPAIRED units.
- **(2) Rule count of the certified units.** The 259 certified units of the claim set come from
  **170 rules**: 169 for the 249 REPAIRED units (agrees with PH-1 (a)), plus 1 rule that has only
  ALREADY_ROBUST units. The claim set has 348 rules.
- **(3) Time to certify, cumulative, of the 259 certified units.**

  | Time limit (s) | 60 | 300 | 600 | 900 |
  |---|---|---|---|---|
  | Certified units | 107 | 203 | 241 | 259 |

  The slowest certified unit took 887 s.
- **(4) The 304 resource-limited units.** 276 timeouts (900 s) and 28 MemoryError (5 GiB). The
  run's total of 31 MemoryError includes 3 R-v4-1 units outside the claim set.
- **(5) Overlap.** The 304 resource-limited units and the 6 NOT_RUN units come from 214 rules.
  40 of these rules also have a certified unit.

## E2-v4-B: the E2-v4 censored units at a larger budget (requested by C on 2026-12-08, `coordination/C/TO_A_2026-12-08.md`; registered 2026-12-08, before any E2-v4-B code or run; the commit time is the registration time)

- **Why.** The E2-v4 census (run 2) certifies 259 of the 577 claim-set units (44.9%). Its
  reachable bound is 98.6%, because 304 units ran out of budget and 6 were not reached. E2-v4-B
  gives exactly those 310 units a larger budget. A unit that certifies there raises the lower end
  of the interval.
- **What A has seen.** A has seen the run-2 classes and the PH-1 amendment (A) counts, including
  the time-to-certify distribution. A has not seen any outcome at the larger budget.
- **Units.** The 310 claim-set units of run 2 that are not certified for lack of budget:
  - 304 RESOURCE_LIMITED (276 timeout at 900 s, 28 MemoryError at 5 GiB);
  - 6 NOT_RUN.

  Not included:
  - the 8 OTHER_ERROR units;
  - the R-v4-1 units (L32);
  - any certified unit.
- **Budget.** 3,600 s per unit (`--timeout 3600`; the parent waits 60 s more, as in E2-v4) and a
  12 GiB address-space cap (`exp_certify.MEMORY`). One unit runs at a time on each runner
  (ubuntu-24.04, 4 vCPU, 16 GB), so that the cap can be met.
- **Model, scope and code.**
  - Model v4, attacker scope (ii), trimmed domain, `--closure`.
  - `exp_certify_v4_census.py` and all code it imports are unchanged.
  - A wrapper, `model_v4/e2v4b_budget.py`, follows the pattern of `e2v4_h4_memretry.py`
    (amendment A3). It sets `MEMORY` to 12 GiB and keeps from the census plan only the shard's
    listed units. Frozen code is not edited.
- **E0 stage.** E0's first stage at SigmaHQ 9688134 runs as in `run_shard.sh`, on the shard's
  rule files only. It uses the same pins (SigmaHQ 9688134, ArgFuscator aeca415) and the same
  pcc-check build.
- **Runner pipeline.**
  - The workflow is a copy of `e2v4.yml`, `e2v4b.yml`, triggered by
    `experiments/infinity/e2v4_actions/RUN_REQUEST_B`.
  - The shard script `run_shard_b.sh` follows `run_shard.sh`.
  - Results are encrypted on the runner as before (RSA-OAEP key wrap, AES-256-CBC) and pushed
    to `results/t25` under `e2v4b/`.
- **Shards.**
  - 63 shards of at most 5 units, in a matrix with `max-parallel: 20` (batches of 20).
  - The assignment is fixed in the committed unit file before the run. Units of one rule share
    a shard where possible.
  - A shard whose rules' run-2 E0 time exceeds 1,200 s gets at most 4 units.
  - The job limit is 355 min. The census stops 330 min after the shard script starts; units
    not reached are NOT_RUN.
  - A job that fails before its census starts, for an infrastructure reason, may be re-run once
    as a whole. Any re-run is reported.
- **Unit list and R39.** The unit file holds no rule names and no keys in plain text:
  - each unit is identified by SHA-256("E2-v4-B/unit/v1/" + json.dumps(key));
  - each rule file by SHA-256("E2-v4-B/rule/v1/" + file name).

  Anyone who rebuilds the public plan could match these values. They mark only that a unit ran
  out of budget in run 2, which is not a verdict. No evadable list is published.
- **Analysis.**
  - Decrypt with `actions_decrypt_all.sh`, outside the repository.
  - Run `analyse.py`, unchanged, on the E2-v4-B run directory.
  - Each shard's `e0_universal_records.jsonl` holds the E0 records filtered to the shard's
    listed units, so `analyse.py`'s plan is exactly the E2-v4-B units.
  - The runner writes to `env.txt` how many listed units it found in its E0 records. A listed
    unit that is absent is counted as NOT_RUN by hand, and this is stated.
- **Censoring.** As in E2-v4:
  - RESOURCE_LIMITED and NOT_RUN units stay in the denominator;
  - OTHER_ERROR and NO_FEASIBLE_GROUP units are reported apart.
- **Report.** Aggregates only.
  - The E2-v4-B classes and the CERTIFIED split (REPAIRED, ALREADY_ROBUST).
  - The timeout/MemoryError split, and the cumulative time to certify at 1,800 and 3,600 s.
  - Detection preservation (`hardened_contains_least`) for newly REPAIRED units.
  - The recomputed claim-set figures over 577: certified = 259 + newly certified, and the
    reachable bound = (certified + E2-v4-B RESOURCE_LIMITED + E2-v4-B NOT_RUN) / 577.
  - The combined estimand is "certified within 900 s and 5 GiB, or else within 3,600 s and
    12 GiB". The 259 run-2 units are not re-run. This is stated with the figure.
  - The headline-5 units and the rule count of the newly certified units are reported as in
    PH-1 amendment (A).
- **Prediction (stated before the run).**
  - The basis:
    - certified units per 300-s window in run 2 fell from 96 (60–300 s) to 38 (300–600 s) and 18
      (600–900 s);
    - in amendment A3, none of 4 MemoryError units finished at 10 GiB.
  - Expected: between **10 and 40** of the 310 units certify (central estimate about 20). The
    certified share rises from 44.9% to between 46.6% and 51.8%.
  - Expected: at most 2 of the 28 MemoryError units certify.
  - The interval narrows only from below. The reachable bound falls only by units that end as
    OTHER_ERROR or NO_FEASIBLE_GROUP.
  - The prediction fails if fewer than 10 or more than 40 units certify. Either outcome is
    reported.
- **If runner time is withheld.** If the jobs cannot run (queue, limits or minutes), this is
  reported. The paper keeps the run-2 interval.

**E2-v4-B code and smoke test (2026-12-08, after the registration above, before the run).**
- Added:
  - `model_v4/e2v4b_budget.py`;
  - `e2v4_actions/e2v4b_select.py`, `e2v4_actions/run_shard_b.sh`, `e2v4_actions/e2v4b_units.json`
    (63 shards; 58 of 5 units, 5 of 4; 310 units, hashed);
  - `.github/workflows/e2v4b.yml`, a copy of `e2v4.yml` with the changes stated in the registration.
- Checks on A's host, against the run-2 E0 records:
  - every shard's rule hashes select exactly its rules;
  - the unit hashes find all 310 units.
- Smoke test on A's host, not counted:
  - one certified run-2 unit that is not an E2-v4-B unit, through `run_shard_b.sh` with a
    one-unit list;
  - E0, selection, census (VERIFIED least in 5 s), encryption, `actions_decrypt_all.sh` and
    the unchanged `analyse.py` all worked.

**E2-v4-B result.**
- **Run.** Actions run 48057299494, attempt 1, triggered at e0bb42d with code 925b9eb. The jobs
  started at 12:12 UTC on 2026-12-08 and the last ended about 04:00 UTC on 2026-12-09.
- **Decryption.** Records were decrypted on A's host with `actions_decrypt_all.sh`, outside the
  repository. Every packed file matches its SHA-256 line in `env.txt`.
- **Analysis.** `analyse.py` was run unchanged. The report items below come from an inline script
  that imports its `unit_class`. Aggregates only.

**Shards.**
- 60 of 63 shards finished. Each found all its listed units in its E0 records (55 × 5 and 5 × 4)
  and completed all of them, with no traceback.
- 3 shards (16, 26, 42) were lost. GitHub reported "The hosted runner lost communication with the
  server", 1 h 22 min to 2 h 44 min into the census step.
  - The likely cause is memory starvation: a unit may use up to 12 GiB on a 16 GB runner.
  - No records were pushed.
  - Under the registration they failed during the census, so they were **not re-run**.
  - Their 15 units (all run-2 timeouts) are counted as NOT_RUN by hand, as registered.

**Classes of the 310 units.**

| Class | Units |
|---|---|
| CERTIFIED | **49** (47 REPAIRED, 2 ALREADY_ROBUST) |
| RESOURCE_LIMITED | 246 (221 timeout at 3,600 s, 25 MemoryError at 12 GiB) |
| NOT_RUN (lost shards) | 15 |
| OTHER_ERROR | 0 |
| NO_FEASIBLE_GROUP | 0 |

**By run-2 cause.**

| Run-2 cause | Units | Certified here | Still RESOURCE_LIMITED | Lost |
|---|---|---|---|---|
| Timeout | 276 | 41 | 220 (207 timeout, 13 MemoryError) | 15 |
| MemoryError | 28 | 3 | 25 (13 timeout, 12 MemoryError) | 0 |
| NOT_RUN | 6 | 5 | 1 | 0 |

**Time to certify (cumulative, 49 units).**

| Within | 900 s | 1,800 s | 3,600 s |
|---|---|---|---|
| Certified units | 12 | 30 | 49 |

- The slowest unit took 3,235 s.
- The 12 units certified within 900 s had timed out or run out of memory in run 2, or had not
  been reached. Run time on shared hosted runners varies, and the memory cap is now larger.

**Recomputed claim-set figures (denominator 577).**
- Certified: 259 + 49 = **308 (53.4%)**.
- Reachable bound: (308 + 246 + 15) / 577 = **98.6%**, unchanged.
- The interval narrows from 44.9–98.6% to **53.4–98.6%**.
- Estimand: certified within 900 s and 5 GiB (run 2), or else within 3,600 s and 12 GiB (E2-v4-B).
  The 259 run-2 units were not re-run.

**Rules.**
- The 49 newly certified units come from 40 rules, 31 of which had no certified unit in run 2.
- The certified units of the claim set now come from **201 of 348 rules**.

**Headline 5.** 3 of the headline 5 were in E2-v4-B (the 3 run-2 timeouts):
- 1 is now certified ALREADY_ROBUST;
- 2 timed out again at 3,600 s.

So 3 of the 5 are certified ALREADY_ROBUST and 2 remain unresolved within the budget.

**Detection preservation.** `hardened_contains_least` is not compared in the runner records (all
131 verified groups give `None`), as in run 2. Run 2's figure came from the separate A2
recomputation. An A2-style recomputation for the 47 new REPAIRED units is not part of this
registration and is not reported.

**Tools.**
- Newly certified: led by `reg` (14) and `net` (7).
- Still resource-limited: led by `powershell` (102), `curl` (34), `schtasks` (28) and
  `netsh` (15).

**Prediction.**
- **Failed.** 49 units certified, above the registered 10–40, and the share, 53.4%, is above
  46.6–51.8%.
- The MemoryError part also failed: 3 of 28 certified, against at most 2.
- The extrapolation from run 2's time-to-certify tail underestimated the gain.
- As predicted, the interval narrowed from below only: no unit became OTHER_ERROR or
  NO_FEASIBLE_GROUP.

## Amendment A-H to R-C-1 (E2-ext) and R-C-2 (E2-ii part (b)): more hosts (requested by C on 2026-12-09; registered by the coordinator before any run under it; the commit time is the registration time)

- **Why.** E2-ext was registered for C's host only, and E2-ii part (b) was to run after it.
  At C's rate they would not finish before the paper's deadline. This amendment adds hosts and
  changes nothing else.
- **What A has seen.** From C's E2-ext records (private, branch `work/c`,
  commit 20df0d9), A read only the keys, to find units without a record. A has read no E2-ext
  or E2-ii part (b) outcome.

**Unchanged.**
- Code: the frozen code, through the registered wrappers, both unedited:
  - `exp_certify_ext.py` for E2-ext;
  - `exp_certify_least_scope2.py` for E2-ii.
- Settings: as registered.
  - E2-ext: `--mode least --domain trimmed --closure --save-least`.
  - E2-ii: least mode, trimmed domain, no `--closure`.
  - Both: 1,800 s per unit and a 5 GiB RLIMIT_AS per worker (`exp_certify.MEMORY`).
- Inputs: the canonical v3 E0 records (`a2c61b3a…`), the records the original E2 used,
  including the hardened YAML. For E2-ext, the merged E2 file (`96834b86…`) gives the time-outs
  and their original hosts.
- Order: E2-ext in ascending u within its two parity parts; E2-ii part (b) in ascending u2.
- Primary-sample rules (u\*, u2\*), measures, analyses, predictions and the stop time
  (2026-12-11 06:00 UTC) are as registered.

**Units.** The lists are private (`ruleproof-infinity-evidence`, `records/A/c_amend/`). Only
their SHA-256 is published here (R39: both are subsets of the EVADABLE units).
- **E2-ext remainder: 81 units.** These are the units of S (258) with no record in C's
  `e2ext_p0` (SHA-256 f1185bd7…171c) or `e2ext_p1` (734c499d…4d6) at commit 20df0d9: 40 of
  part 0 and 41 of part 1. The list, `e2ext_remaining.jsonl`, has SHA-256 3e003ef4…4d0f; each
  line is a key with its original host.
- **E2-ii part (b): 159 units.** These are all units of the merged E2 file that have every group
  `VERIFIED least` or INFEASIBLE and at least one `VERIFIED least`, in ascending u2. The list,
  `e2ii_b_units.jsonl`, has SHA-256 ca8ab881…9686. All 159 are in the v3 records.

**Hosts and slices.**
1. **A's host** (4 cores, 15 GiB, `nice 19`, `RULEPROOF_ACCOUNT=A`).
   - It starts at once with E2-ii part (b) positions 0–29 of the u2 order (the registered target
     of 30), as two processes: even and odd positions, each in ascending u2.
   - If no other host takes positions ≥ 30, A continues in ascending u2 to the stop time.
2. **GitHub-hosted runners** (ubuntu-24.04, 4 vCPU, 16 GB, `RULEPROOF_ACCOUNT=GHA`). These run
   only if the author adds a repository secret that decrypts the input bundle. It is set
   in the repository settings.
   - Inputs: the units and the needed v3 record lines, AES-256 encrypted in the repository.
   - Results: encrypted with the RSA public key as in E2-v4-B, pushed to
     `results/t25`.
   - Slices: the E2-ext remainder in shards of at most 8 units (at most 4 per parity part, the
     two parts as two processes), and E2-ii part (b) positions 30–158 in shards of at most 8
     units (two processes).
   - At most 20 jobs at once; the job limit is 355 min.
   - This route is registered here. If it starts, its run id and shard map are added before its
     records are read.
3. **C's host** continues E2-ext as before.
4. **B or D** may take a slice of either list by the same rules, after the slice is written to
   the registry.

**Duplicates and pooling.**
- If a unit runs on more than one host, the primary record is C's local record, then A's host,
  then GitHub, then B, then D. Other records of that unit are reported separately.
- Results are reported per host and pooled.
- The host of each record and the host of the original 900 s time-out are kept, so R-C-1's split
  by original host still applies. A unit decided only on a faster host is labelled with that
  host. The R-C-1 label "decided within 1800 s on host C" becomes "decided within 1800 s on host
  H".
- A runner lost during a unit leaves that unit without a record. It is counted as not completed,
  never as a success, and the shard is not re-run (as in E2-v4-B).

**A-H: GitHub route prepared (2026-12-09, before any run under it).**
- Files:
  - `experiments/infinity/c_actions/c_shard.sh` and `c_select.py`;
  - `.github/workflows/c-ah.yml`, triggered by `c_actions/RUN_REQUEST`;
  - `inputs.tgz.enc`, AES-256 encrypted, with the key in the private evidence repository
    (`keys/e2c_input.key`). It holds the v3 records `a2c61b3a…`, the 81 merged-E2 time-out lines
    and the shard map.
- Shards: 19, all in one wave of at most 20.
  - `ext-0`…`ext-8`: 81 units, at most 5 per parity part, in ascending u.
  - `ii-0`…`ii-9`: part-(b) positions 30–158, 13 consecutive positions per shard (the last 12),
    on two processes.
- Smoke test on A's host (not counted): one fast completed E2 unit through each route, with a
  test key. It gave `VERIFIED least` in 7 s and 6 s, `RULEPROOF_ACCOUNT=GHA`, and the round trip
  of encryption, SHA-256 check and decryption worked. One defect was found and fixed before
  commit: the pack hash failed on the `saved` directory.
- **The run starts only after the author adds the repository secret `E2C_INPUT_KEY`.**
- A's host started its slice (part (b) positions 0–29) at 05:01 UTC.

**A-H: GitHub run started.**
- Actions run **48235693699**, triggered at b14c745 with code a77c6f0, after the author added
  `E2C_INPUT_KEY`; 19 jobs (`ext-0`…`ext-8`, `ii-0`…`ii-9`).
- 2 min after the slice step began, 18 jobs were past decryption and none had failed.
- Results go to `results/t25` under `ah/run-48235693699-1/`.

**A-H: A's host slice moved to GitHub (registered 2026-12-09 ~06:05 UTC, before the moved units
run).**
- **Why.** A's container restarted at about 05:33 and 06:00 UTC, stopping both processes each
  time. It is reclaimed when idle, so the slice cannot run reliably there.
- **What A's host had.** 12 of the 30 units of part-(b) positions 0–29 have A-host records
  (5 + 7, intact). They stay as A-host records. A saw the step lines of its own log, which show
  outcomes for some of these units; nothing has been tabulated.
- **What moves.** The other 18 units of positions 0–29 now run on GitHub, in run `c-ah2`
  (`.github/workflows/c-ah2.yml`, trigger `c_actions/RUN_REQUEST_2`).
  - Shards `iiA-0`…`iiA-2`, 6 units each, on two processes.
  - Code, settings, key and pack as in the A-H GitHub route; the inputs are in `inputs2.tgz.enc`.
- **What stops.** A's host processes are not restarted, so no unit runs twice.
- Everything else in A-H is unchanged.

**A-H runs collected (2026-12-09 08:15 UTC; counts only, no outcome tabulated by A).**
- **Runs.** Both runs completed and every job succeeded. No lost runner and no re-run.
  - c-ah, run 48235693699: 19 of 19 jobs.
  - c-ah2, run **48240444843**: 3 of 3 jobs.
- **Integrity.** Every packed file matches the SHA-256 lines in its `env.txt`. There are 228
  records with 228 unique keys, all with `host.account = GHA`.
- **One log traceback** (`ext-2`, part 0). A worker was interrupted by its alarm inside
  `conn.close()` after the time-out. The parent wrote that unit's `timeout` record, so no record
  is missing.
- **E2-ext.** GitHub ran 81 of the 81 listed units. C's local records at b9ef80c number 195. The
  two sets overlap on 18 units, where C's record is primary (A-H). Their union covers **258 of
  258 units of S**, so u\* = 1 and the primary set is all of S.
- **E2-ii part (b).** **159 of 159 units** have a record: A's host 12, GitHub c-ah2 18 and
  GitHub c-ah 129. So u2\* = 1 and the primary sample is all 159.
- **Where.** The decrypted records are private, in `ruleproof-infinity-evidence` main
  (`records/A/ah_gha/`, commit 4ddfe0d, with a README of hashes) and `records/A/e2ii_b/` (A's host).
- **Next.** C analyses them with its registered E2-ext and E2-ii scripts, reporting per host and
  pooled.
**E2-v4-B result: check by C (2026-12-09, after A's entry f7f8b0c).** C decrypted the same
encrypted records independently (`actions_decrypt_all.sh`, outside the repository, with the
private key read from the evidence repository and deleted afterwards) and checked each of the 60
finished shards against the `sha256sum` lines in its `env.txt`: 60 of 60 match. The runners'
own counts agree: 295 of 295 listed units found, 295 records, no traceback. `analyse.py`, run
unchanged, gives the same classes as A's entry: 49 CERTIFIED (47 REPAIRED, 2 ALREADY_ROBUST) and
246 RESOURCE_LIMITED (221 timeout, 25 MemoryError), with 15 NOT_RUN from the 3 lost shards.
Recomputed from the records with `analyse.unit_class`: 12, 30 and 49 certified units within
900, 1,800 and 3,600 s, slowest 3,235 s; 40 rules among the 49. The claim-set figures 308/577 =
53.4% and (308 + 246 + 15)/577 = 98.6% follow. Not rechecked by C: the 201-rule total and the
headline-5 statement, which need the run-2 records (A's PH-1 amendment (A)). Manuscript §7.4,
Table 1, the abstract, Fig. 6 and S12 now carry these figures.

**E2-R result (C, 2026-12-09; R-C-4 with amendments A1–A4; analysis with the pre-committed
`e2r_tallies.py`, 52b8060). Aggregates only.**
- **Coverage.** The whole population of 476 units has a record, so by the registered stop rule
  the run is a census, finished before the stop time: C positions 0–191 of part 0 (192 records,
  SHA-256 730e81be…), B part-0 positions 192–231 (40) and part 1 (229), A positions 232–246
  (15). Every key is in the population, none twice; u\* = 476.
- **Memory-guard pauses.** `e2r_tallies.py` takes one set of guard logs for all hosts. Given C's
  log, it also flagged 3 units run on B's host, whose wall-clock times overlap C's one pause; C's
  guard cannot pause B's host. Reported as registered in spirit (pauses per host): 1 unit, on C,
  is in the separate paused row (resource-limited). The script's literal output (4 units in the
  paused row, primary 187/472 = 39.6%, 95% CP 35.2–44.2%) is kept beside the per-host figures.
- **Primary (475 units).** Certified (every group VERIFIED least within 900 s and 5 GiB) **190
  (40.0%, 95% Clopper–Pearson 35.6–44.6%)**; resource-limited 284; decided not certified 1. The
  reachable bound is 99.8%.
- **Strata.** v3 EVADABLE: 174 of 456 (38.2%, 33.7–42.8%). The 19 units whose v3 ROBUST verdict
  flipped under scope (ii) (E10): 16 certified, 3 resource-limited.
- **Hosts.** C 76/191, B part 0 16/40, B part 1 86/229, A 12/15. Hosts ran different rank
  ranges; the pooled row is the estimate.
- **Rules.** 309 rules attempted, 122 with a certified unit.
- **Groups.** 432 VERIFIED least, 417 INFEASIBLE, 5 CHECKER_ERROR (4 exit −6, 1 exit −9;
  resource), 156 with no outcome. Least-repair sizes of certified groups (states): min 532,
  quartiles 7,832 / 19,678 / 41,975, max 273,738.
- **Hardened comparison** ("v3 hardening (built for scope (i)) vs scope-(ii) least", never pooled
  with E2's H4/H5): of the 432 VERIFIED groups, H contains the scope-(ii) least repair in 202
  (equal in 73) and misses part of it in 87; 143 were not compared.
- **E3 on these least repairs.** Closed under τ⁺: 3 groups; not closed: 59; undecided: 370
  (never counted as closed).
- **Censoring profile.** Certified units have fewer modelled modifiers (median 5 against 6) and
  faster v3 decisions (median 0.39 s against 0.73 s); resource-limited units are led by
  powershell (96), reg (40), schtasks (26), curl (24) and netsh (15).
- **Expectation (qualitative, registered).** The scope-(ii) share was expected to be at most
  E2's on comparable units. On the EVADABLE stratum it is 38.2% (33.7–42.8%) against E2's 34.8%
  (scope (i), 457 units): not borne out on its face, but E2's share lies inside this interval, so
  the data do not separate the two. The runs also differ in hosts and load.

**E2-ext result (C, 2026-12-09; R-C-1 with amendment A-H; analysis with the pre-committed
`e2ext_survival.py`, 002e444). Aggregates only.**
- **Coverage.** All 258 units of S have a record, so u\* = 258 and the attempted prefix is the
  whole of S (a census): 195 from C's host and 63 from the A-H GitHub run 48235693699 (shards
  `ext-0`…`ext-8`, 22 of 22 A-H shards matching their `env.txt` SHA-256 lines). 18 units ran on
  both; C's record was kept, as registered. With every unit recorded, C stopped its local E2-ext
  processes at 2026-12-09 08:01:14 UTC (units in flight were stopped and have their GitHub
  record), so that no later C record could replace a tabulated one; the stop is before the
  registered stop time.
- **Result at 1,800 s and 5 GiB.** 36 certified (**14.0%, 95% CP 10.0–18.8%**), 222
  resource-limited. By host: C 28 of 195 (14.4%, 9.8–20.1%), GitHub 8 of 63 (12.7%, 5.6–23.5%);
  the hosts ran different units, so the per-host shares are not a host comparison.
- **Cross-check of A's decryption** (private 4ddfe0d, `records/A/ah_gha/`): all 44 GitHub record
  files are byte-identical to C's own decryption, and A's 12 host records for part (b) are the ones
  used here.
- **Survival (share not yet certified).** 98.8% at 300 s, 95.0% at 600 s, 93.8% at 900 s, 90.3% at
  1,200 s, 87.6% at 1,500 s and 86.0% at 1,800 s; the first certification came at 267 s.
- **Reading.** Every unit of S timed out at 900 s in E2, yet 16 certify within 900 s here: run
  time varies between hosts and loads, so a time-out at the budget is not a property of the
  unit alone. Doubling the budget certifies about one unit in seven of E2's time-outs under v3
  and scope (i); 86% stay resource-limited.
- **One traceback.** In shard `ext-2`, the time-out alarm fired while a worker was closing its
  pipe; the unit is recorded as a time-out, and no record is affected.

**E2-ii result (C, 2026-12-09; R-C-2 with amendments A1 and A-H; analysis with the
pre-committed `e2ii_tally.py`, 6a65038). Aggregates only.**
- **Part (a)** (the 19 E10 flips) is as reported on 2026-12-06 (C finding F-C-8): P-ii-1 holds in
  20 of 20 decided groups; P-ii-2 holds in 10 of 10 completed units, 9 undecided; P-ii-3 true in
  20 of 20.
- **Part (b) coverage.** All 159 units were run, so u2\* = 159 and the primary sample is the
  whole of (b), far above the registered target of 30: 12 on A's host (positions 0–29, before
  A's container restarts) and 147 on GitHub (`ii-0`…`ii-9`, positions 30–158, run 48235693699;
  `iiA-0`…`iiA-2`, the other 18 of positions 0–29, run 48240444843). Every key once.
- **Units.** 40 completed; 119 MemoryError at 5 GiB per worker (10 on A's host, 109 on GitHub),
  each after its last step "least checked", that is, in the scope-(i)/(ii) comparison, as in part (a). Their groups still carry 138 VERIFIED least and 90 INFEASIBLE outcomes.
- **Groups.** 197 VERIFIED least under scope (ii), 100 INFEASIBLE; the scope-(i)/(ii) comparison
  was decided in 78 groups and undecided in 219 (never counted for or against a prediction).
- **P-ii-1 (ρ_i ⊆ ρ_ii where decided): 78 of 78, 0 violations.** Prediction holds.
- **Per host.** A's host: 12 units (2 completed, 10 MemoryError), 4 decided groups, P-ii-1 4 of
  4, P-ii-3 4 of 4, ρ_ii = ρ_i in 2. GitHub: 147 units (38 completed, 109 MemoryError), 74
  decided groups, P-ii-1 74 of 74, P-ii-3 74 of 74, ρ_ii = ρ_i in 24. Pooled as above.
- **P-ii-3 (consistency with E2's `already_robust_for_tau_plus`): 78 of 78 decided groups
  match, 0 mismatches.**
- **Exploratory (no prediction).** ρ_ii = ρ_i in **26 of 78 decided groups (33.3%, 95% CP
  23.1–44.9%)**: in a third of the decided groups, freeing the first token adds nothing to the
  least repair. The decided groups are those whose comparison fitted in memory, so this share
  is for that subset, not for all of (b).
