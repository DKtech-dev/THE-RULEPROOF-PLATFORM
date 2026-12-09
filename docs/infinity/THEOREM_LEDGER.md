# Theorem ledger (RULEPROOF INFINITY)

**Status values.**

- **Coq**: machine-checked with Coq 8.18. `Print Assumptions` reports "Closed under the global
  context", and `make check` finds no `Admitted`, `admit`, `Axiom`, `Parameter` or `Abort`.
- **Paper**: a written proof that has not been mechanised.
- **Known**: a result from the literature, cited and not claimed.
- **Empirical**: tested, not proved.

Build evidence: `formal/build-infinity.log` covers Pcc, AuditPcc, PccExtract and NoLeast.
`formal/build.log` covers the submitted artifact and `formal/build-research.log` covers OMEGA;
both were left untouched.

| ID | Statement | Status | Where | Notes |
|---|---|---|---|---|
| T1 | Universal reduction: a rule is robust iff τ(L_v ∩ D) ⊆ L_v for every realisable assignment v | Coq (both directions since 2026-12-05; before, only "if") | `Robust.v` `universal_reduction`, `universal_reduction_converse`, `universal_reduction_iff` | OMEGA. Assignment realisability is decided by the solver (trusted) |
| T2 | Image cover and conjunction splitting | Coq | `Robust.v` `image_cover`, `image_conj` | OMEGA |
| T3 | Polarity-aware widening: P1 and P3 | Coq | `Robust.v` `hardening_p1`, `hardening_p3` | OMEGA |
| T4 | ρ(L) = L ∪ τ(L) is the least language with P1 and P3 | Coq | `Pcc.v` `least_repair` | Elementary. For rational τ and regular L it is regular by Elgot–Mezei (Known) |
| T5 | ρ idempotent on L ⇔ ρ(L) τ-closed | Coq | `Pcc.v` `rho_idempotent_iff` | |
| T6 | τ*(L) is the least τ-closed superset of L | Coq | `Pcc.v` `cl_least_closed` | |
| T7 | τ*(L) = ρ(L) iff ρ(L) is closed (a decidable per-rule criterion) | Coq | `Pcc.v` `one_shot_suffices`, `one_shot_iff` | Modest: an elementary fixpoint fact |
| T8 | Robust against the iterated attacker ⇔ τ-closed | Coq | `Pcc.v` `iterated_robust_iff` | |
| T9 | Stage certificate soundness: L(B) = T(L(A)) | Coq | `Pcc.v` `stage_ok` | Functional bisimulation plus dead set |
| T10 | Inclusion certificate soundness | Coq | `Pcc.v` `incl_ok` | Antichain invariant; fuel-bounded ε-closure |
| T11 | Chain composition | Coq | `Pcc.v` `chain_ok` | |
| T12 | Robust, repair (P1, P3) and least (P5) claims | Coq | `Pcc.v` `robust_ok`, `repair_ok`, `least_ok` | |
| T13 | Evadable claim (membership, transducer runs, rejection) | Coq | `Pcc.v` `evadable_ok` and helpers | |
| T14 | Extraction of T9–T13 to OCaml (`pcc-check`) | Coq definitions, extraction trusted | `PccExtract.v`, `pcc/` | Extraction, compiler and driver parser are in the TCB |
| T15 | Theorem W(a): for `contains 'xy'` under caret insertion, ρ(L) = Σ*x^*yΣ* is the least robust repair | Coq | `NoLeast.v` `rho_eq`, `R_least` | |
| T16 | Theorem W, overshoot: every positive Boolean wildcard combination that contains ρ(L) contains a word outside it | Coq | `NoLeast.v` `W_overshoots` | Stronger than (b) |
| T17 | Theorem W(b): ρ(L) ∉ W⁺ | Coq | `NoLeast.v` `R_not_W` | |
| T18 | Theorem W(c, d): no least and no minimal robust repair in W⁺ | Coq | `NoLeast.v` `no_least_W`, `no_minimal_W` | Part (b) is an instance of known dot-depth-1/2 theory (Pin–Weil; Place–Zeitoun; UNVERIFIED citations). Present (c) and (d) as an application to rule repair, not as new language theory |
| T18a | Theorem W for the one-shot P1/P3 reading (S ⊇ L, τ(L) ⊆ S) | Coq | `NoLeast.v` `R_least1`, `no_least_W1`, `no_minimal_W1` | Added after internal review |
| T18b | Theorem W under Sigma's default case-insensitive matching (per-code-point fold fixing x, y, ^, z; only ^ folds to ^) | Coq | `NoLeast.v` `Rci_not_W`, `no_least_W_ci`, `no_minimal_W_ci`; letter instance `NoLeastLetters.v` (`contains 'ab'`, ASCII lowercase fold) | Added after internal review. The hypotheses never required caseless x, y; the letter instance shows it |
| T18c | Theorem W_N: relative to a length bound N, every W⁺ formula agreeing with ρ(L) on words of length ≤ N has size ≥ (K′+1)(K′+4)/2 (2K′+3 ≤ N; also case-insensitively), and an explicit formula of size Σ_{k<N/2}(k+4) + 2(N/2+3) agrees with ρ(L); both N²/8 + O(N) | **Coq** (`BoundedW.v`: `bounded_lower_bound`, `bounded_lower_bound_ci`, `U_agrees`, `size_U`, `W_N`; no axioms) | Part of `make -C formal` since 2026-12-08 (previously compiled separately from an audit folder) | |
| T19 | Proposition A: class-level image equals character-level image for class-saturated languages | **Coq** (`ClassAbs.v`: `reflects_img`, `reflects_chain`, `robust_chars`, `repair_chars`, `least_chars`; axiom-free); differential test | FORMAL_CONTRACT §3.5; `tests/test_pcert.py::test_class_abstraction_differential`; `formal/build-infinity.log` | That the producer meets `wf` stays in the TCB for PCC 1 certificates (decided by the checker for PCC 2, T19a). **Corrected**: the first statement ("fixed class word") was false for multi-character flips |
| T19a | Verified decision of Proposition A's conditions for character-level stages carried by the certificate (PCC 2); the class transducers are computed by the checker as alpha of them | **Coq** (`CharStage.v`: `kind_wf`, `cstage_wf`, `robust_c_ok`, `repair_c_ok`, `least_c_ok`; axiom-free); extracted into `pcc-check` | FORMAL_CONTRACT §3.5; `tests/test_pcc2.py`; `formal/build-infinity.log` | Added 2026-12-05. Applies to PCC 2 certificates only; every E1/E2/E3 result before E1c is PCC 1. Still trusted: that the certificate's character stages and flip table are the model's |
| T20 | Certificate completeness: every true robust or least claim over these chains has a certificate | Coq (2026-12-08; written by B, compiled by A, no axioms) | `formal/theories/InclComplete.v` (`incl_complete`, `check_incl_iff`, `eclose_exact`), `StageComplete.v` (`stage_complete`, `chain_complete`, `robust_complete`, `repair_complete`, `least_complete`) | for the class-level checker of `Pcc.v` |
| T21 | Robustness ∈ PSPACE, for labels evaluable in polynomial space (code-point intervals) | Paper | FORMAL_CONTRACT §4 | Standard construction. The label hypothesis was added after internal review CH-B-2: without it the statement is false |
| T22 | Robustness is PSPACE-hard (regex rule, one insertion transducer) | Paper | FORMAL_CONTRACT §4 | Reduction from regex universality (Known: Meyer–Stockmeyer) |
| T23 | Polynomial certificates for all robust instances would imply PSPACE ⊆ NP | Paper | FORMAL_CONTRACT §4 | Corollary of T22 |
| T24 | For general rational τ, τ*(L) can be non-regular; iterated robustness is undecidable in general | Known | Regular model checking literature | Not claimed |
| T25 | τ_p ⊆ τ⁺_p (the model over-approximates ArgFuscator) | Empirical | differential tests; counterexample replay | Modelling claim, not provable without a formal semantics of ArgFuscator |

## Not proved (explicitly)

- The agreement between RuleProof's Python matcher or compiler and the Coq semantics
  (OMEGA's README records exhaustive testing).
- The agreement between Sigma backends (pySigma to KQL, SPL or Elastic) and RuleProof's
  semantics. This is out of scope and appears as L-entries in LIMITATIONS_REGISTER.md.
- For PCC 1 certificates: that the producer's partition and transducers satisfy the conditions
  of Proposition A (`wf` in `ClassAbs.v`). The proposition itself is mechanised. For PCC 2
  certificates the checker decides the conditions (T19a); not proved there is that the character
  stages in the certificate are ArgFuscator's (T25, and the one-output expansion, FORMAL_CONTRACT
  §3.5 item 4).
- Whether the regular expressions for least repairs are exponentially large on real rules.
  This is open; sizes are reported empirically.

Added 2026-12-08: negated atoms (Theorem W parts (c), (d) over the Boolean closure of wildcard languages) are mechanised in `formal/theories/BooleanW.v` (`R_not_BW`, `no_least_BW`, `no_minimal_BW`, `no_least_BW1`, `no_minimal_BW1`; no axioms; written by B, compiled by A). The Ω(√N) size bound for negated atoms stays a paper argument.

## Status update 2026-12-08 (C; appended, rows above unchanged)

- T18: the Pin–Weil (Theory Comput. Syst. 1997) and Place–Zeitoun (Theory Comput. Syst. 2019)
  citations were checked against the publisher records in `docs/infinity/manuscript/CITATION_CHECK.md`;
  the "UNVERIFIED" note above is superseded. The author's own reading of the sources (L18) is still open.
- T20 (certificate completeness for the PCC 1 claim checkers) and the negated-atom variants of
  Theorem W (`BooleanW.v`) are built by `formal/Makefile` since 85103d2; they were compiled
  single-file and checked axiom-free in `coordination/C/COQ_CHECK_BooleanW_T20.txt`.
- T24 (correction): robustness of L itself against τ\* is decidable for rational τ and regular L
  (Proposition 4(b): it is the closure check τ(L) ⊆ L). What is undecidable in general is whether a
  given language covers τ\*(L), or robustness against τ\* on a restricted domain (reachability).
  The row above is superseded on this point.
